#!/usr/bin/env python3
"""Long-audio transcription with FunASR (SenseVoiceSmall or Paraformer), with resumable silence-aware chunks.

Requires: funasr, torch, torchaudio, numpy, soundfile (optional); ffmpeg on PATH for
decoding compressed audio and silence detection. Outputs retain raw rich tokens plus
review-friendly cleaned text and per-chunk timestamps. No wording is rewritten.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time, wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = Path(os.environ.get("LECTURE_ASR_HOME", str(SKILL_ROOT / "models"))) / "sensevoice-small"


def log(s: str) -> None:
    print(s, flush=True)


def short_ts(sec: float) -> str:
    sec = max(0, int(round(sec))); h, sec = divmod(sec, 3600); m, sec = divmod(sec, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def srt_ts(ms: int) -> str:
    ms=max(0,int(ms)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def file_sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(8*1024*1024), b""): h.update(b)
    return h.hexdigest()


def safe_stem(path: Path) -> str:
    return re.sub(r"[^\w.\-]+", "_", path.stem, flags=re.UNICODE).strip("._") or "transcript"


def atomic(path: Path, text: str) -> None:
    tmp=path.with_name(path.name+".tmp"); tmp.write_text(text,encoding="utf-8",newline="\n"); os.replace(tmp,path)


def clean_tags(raw: str) -> str:
    return re.sub(r"<\|[^|>]+\|>", "", raw).strip()


def to_wav16k(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True,exist_ok=True)
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-i",str(src),"-vn","-ac","1","-ar","16000","-c:a","pcm_s16le",str(dst)]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace")
    if p.returncode!=0: raise RuntimeError(f"ffmpeg failed: {p.stderr[-500:]}")


def is_wav16k_mono_pcm16(path: Path) -> bool:
    try:
        with wave.open(str(path),"rb") as r:
            return r.getnchannels()==1 and r.getsampwidth()==2 and r.getframerate()==16000 and r.getcomptype()=="NONE"
    except (wave.Error, EOFError, OSError):
        return False


def silence_intervals(wav: Path) -> list[tuple[float,float]]:
    # Routine-level pauses. If the recording is continuously noisy, fall back to uniform boundaries.
    cmd=["ffmpeg","-hide_banner","-nostats","-i",str(wav),"-af","silencedetect=noise=-30dB:d=0.3","-f","null","NUL" if os.name=="nt" else "/dev/null"]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace")
    starts=[]; ends=[]; text=p.stderr
    for m in re.finditer(r"silence_start:\s*([0-9.]+)",text): starts.append(float(m.group(1)))
    for m in re.finditer(r"silence_end:\s*([0-9.]+)",text): ends.append(float(m.group(1)))
    return [(a,b) for a,b in zip(starts,ends) if b>a]


def plan_boundaries(duration: float, target: float, gaps: list[tuple[float,float]]) -> list[tuple[float,float]]:
    cuts=[0.0]; target_pos=target
    while target_pos < duration - target*0.35:
        # Prefer a quiet point within ±45 s of the target; nearest sufficient pause wins, longer pause breaks ties softly.
        options=[]
        for a,b in gaps:
            mid=(a+b)/2; dist=abs(mid-target_pos); dur=b-a
            if dist <= 45 and dur >= 0.30 and mid > cuts[-1]+30 and mid < duration-20:
                options.append((dist-2.0*min(dur,1.5),mid))
        cut=min(options)[1] if options else target_pos
        cuts.append(round(cut,3)); target_pos=cut+target
    cuts.append(round(duration,3))
    return [(cuts[i],cuts[i+1]) for i in range(len(cuts)-1) if cuts[i+1]-cuts[i]>0.2]


def write_chunk(wav: Path, dst: Path, a: float, b: float) -> None:
    with wave.open(str(wav),"rb") as r:
        if r.getnchannels()!=1 or r.getsampwidth()!=2 or r.getframerate()!=16000:
            raise RuntimeError("expected 16 kHz 16-bit mono PCM WAV")
        start=int(round(a*r.getframerate())); n=int(round((b-a)*r.getframerate()))
        r.setpos(start); data=r.readframes(n)
    with wave.open(str(dst),"wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(data)


def render_md(meta: dict[str,Any], segs: list[dict[str,Any]]) -> str:
    out=[f"# 逐段转写稿 · {meta['input_name']}","",f"- 引擎：{meta.get('engine','FunASR')}（FunASR {meta.get('funasr_version','')}）；语言：{meta['language']}",f"- 时长：{short_ts(meta['duration'])}；分段数：{len(segs)}；生成时间：{meta['finished_at']}","- 说明：ASR 原始输出，按静音处分块整段识别。术语、数字、公式必须结合原音/教材复核；每块的精确起止时间见同名 JSON。",""]
    for s in segs:
        out += [f"### {short_ts(s['start'])}–{short_ts(s['end'])}（原音 {s['start']:.2f}s–{s['end']:.2f}s）","",s["text"],""]
    return "\n".join(out)


def checkpoint_matches(previous: dict[str,Any] | None, input_sha256: str, chunk_seconds: float, model_dir: str, language: str) -> bool:
    """Reuse FunASR partial results only for the same source, model, language and chunk size."""
    return bool(previous) and previous.get("input_sha256")==input_sha256 and previous.get("chunk_seconds")==chunk_seconds and previous.get("model_dir")==model_dir and previous.get("language")==language


def main() -> int:
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8",errors="replace"); sys.stderr.reconfigure(encoding="utf-8",errors="replace")
    ap=argparse.ArgumentParser(description="FunASR SenseVoiceSmall/Paraformer long-audio transcriber with checkpointed chunking")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--model-dir", default=str(DEFAULT_MODEL))
    ap.add_argument("--language", default="zh", choices=["zh","auto"])
    ap.add_argument("--chunk-seconds", type=float, default=180.0)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--device", default="cpu")
    args=ap.parse_args()
    out_dir=Path(args.output_dir).expanduser().resolve(); out_dir.mkdir(parents=True,exist_ok=True)
    model_dir=Path(args.model_dir).expanduser().resolve()
    if not (model_dir/"model.pt").is_file(): raise FileNotFoundError(f"SenseVoiceSmall weights not found: {model_dir}/model.pt")
    # FunASR 1.4.29 / newer PyTorch compatibility for Paraformer's torch.jit decorators.
    import torch
    if not hasattr(torch.jit, "script"):
        torch.jit.script = torch.jit._script.script
        torch.jit.script_method = torch.jit._script.script_method
    # The official funasr/paraformer-zh checkpoint is a legacy trusted pickle. Only load model weights you obtained from a trusted source.
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from funasr import AutoModel
    import funasr
    from funasr.utils.postprocess_utils import rich_transcription_postprocess
    model_config = (model_dir / "config.yaml").read_text(encoding="utf-8", errors="replace") if (model_dir / "config.yaml").exists() else ""
    model_name = "Paraformer" if re.search(r"(?m)^model:\s*Paraformer\s*$", model_config) else "SenseVoiceSmall"
    log(f"Loading local FunASR {model_name} from {model_dir}")
    t0=time.perf_counter(); model=AutoModel(model=str(model_dir),device=args.device,disable_update=True); log(f"Model ready in {time.perf_counter()-t0:.1f}s")
    work=out_dir/"_work"; work.mkdir(exist_ok=True)
    manifest={"tool":"lecture-transcriber-funasr","version":"1.0.0","engine":f"FunASR/{model_name}","funasr_version":getattr(funasr,"__version__","unknown"),"files":[]}
    for raw_in in args.inputs:
        src=Path(raw_in).expanduser().resolve()
        if not src.is_file(): raise FileNotFoundError(str(src))
        base=safe_stem(src); json_path=out_dir/f"{base}.json"; md_path=out_dir/f"{base}.md"; txt_path=out_dir/f"{base}.txt"; srt_path=out_dir/f"{base}.srt"; partial=out_dir/f"{base}.partial.json"
        if json_path.exists() and not args.overwrite:
            old=json.loads(json_path.read_text(encoding="utf-8")); log(f"SKIP completed: {src.name}"); manifest["files"].append({"input":str(src),"status":"cached","json":str(json_path),"duration":old["meta"]["duration"],"segments":len(old["segments"])}); continue
        if partial.exists() and not args.overwrite: partial.unlink()
        wav=work/(base+".16k.wav")
        if src.suffix.lower()==".wav" and is_wav16k_mono_pcm16(src): wav=src
        else:
            log(f"Decoding {src.name} -> 16 kHz mono PCM"); to_wav16k(src,wav)
        with wave.open(str(wav),"rb") as wr: duration=wr.getnframes()/wr.getframerate()
        gaps=silence_intervals(wav); bounds=plan_boundaries(duration,args.chunk_seconds,gaps)
        log(f"{src.name}: {duration:.1f}s, {len(gaps)} pauses, {len(bounds)} chunks")
        chunk_dir=work/base; chunk_dir.mkdir(exist_ok=True)
        started=time.perf_counter(); results=[]; processed_audio=0.0
        # Resume: reuse completed chunk records only when the unchanged partial checkpoint exists.
        if partial.exists():
            old=json.loads(partial.read_text(encoding="utf-8"))
            if checkpoint_matches(old,file_sha256(wav),args.chunk_seconds,str(model_dir),args.language): results=old.get("segments",[])
        for idx,(a,b) in enumerate(bounds,1):
            if idx<=len(results):
                continue
            cpath=chunk_dir/f"chunk_{idx:03d}.wav"; write_chunk(wav,cpath,a,b)
            tc=time.perf_counter()
            gen_kwargs=dict(input=str(cpath),cache={},language=args.language,use_itn=True,batch_size_s=60)
            if model_name=="SenseVoiceSmall":
                gen_kwargs["output_timestamp"]=True
            pred=model.generate(**gen_kwargs)
            elapsed=time.perf_counter()-tc; processed_audio += b-a
            item=pred[0]; raw=item.get("text",""); clean=rich_transcription_postprocess(raw) if "<|" in raw else raw.strip(); words=item.get("words",[]) or []; stamps=item.get("timestamp",[]) or []
            # Paraformer may emit spaces between Chinese characters; join those for a readable raw transcript without altering wording.
            if model_name=="Paraformer": clean=re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", clean)
            toks=[]
            if len(words)==len(stamps):
                for w,ts in zip(words,stamps): toks.append({"text":w,"start_ms":int(ts[0])+round(a*1000),"end_ms":int(ts[1])+round(a*1000)})
            results.append({"id":idx,"start":a,"end":b,"text":clean,"raw_text":raw,"tokens":toks,"native_timestamps":stamps if stamps and not toks else []})
            chk={"input":str(src),"input_sha256":file_sha256(wav),"chunk_seconds":args.chunk_seconds,"model_dir":str(model_dir),"language":args.language,"segments":results}
            atomic(partial,json.dumps(chk,ensure_ascii=False,indent=2))
            log(f"  [{short_ts(a)}–{short_ts(b)}] ({elapsed:.1f}s, RTF {elapsed/(b-a):.3f}) {clean[:85]}{'…' if len(clean)>85 else ''}")
        elapsed=time.perf_counter()-started
        finished=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        meta={"input":str(src),"input_name":src.name,"input_bytes":src.stat().st_size,"input_sha256":file_sha256(src),"prepared_wav_sha256":file_sha256(wav),"engine":f"FunASR/{model_name}","funasr_version":getattr(funasr,"__version__","unknown"),"model_dir":str(model_dir),"language":args.language,"duration":round(duration,3),"chunk_target_seconds":args.chunk_seconds,"use_itn":True,"output_timestamp":model_name=="SenseVoiceSmall","elapsed_seconds":round(elapsed,2),"rtf":round(elapsed/duration,4),"finished_at":finished,"finished_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),"warning":"Raw ASR output. Chinese ASR can misrecognise homophones/technical terms; verify names, numbers and formulas against the audio/textbook. Chunk timestamps are approximate; token timestamps, if present, are model-derived and unverified."}
        payload={"meta":meta,"segments":results}; atomic(json_path,json.dumps(payload,ensure_ascii=False,indent=2)); atomic(md_path,render_md(meta,results)); atomic(txt_path,"\n\n".join(f"[{short_ts(s['start'])}] {s['text']}" for s in results)+"\n")
        srt=[]
        for i,s in enumerate(results,1): srt.append(f"{i}\n{srt_ts(round(s['start']*1000))} --> {srt_ts(round(s['end']*1000))}\n{s['text']}\n")
        atomic(srt_path,"\n".join(srt)); partial.unlink(missing_ok=True)
        if wav!=src: wav.unlink(missing_ok=True)
        try: shutil.rmtree(chunk_dir)
        except OSError: pass
        log(f"DONE {src.name}: {len(results)} chunks, {elapsed:.1f}s elapsed, RTF {elapsed/duration:.3f}")
        manifest["files"].append({"input":str(src),"status":"completed","json":str(json_path),"markdown":str(md_path),"text":str(txt_path),"srt":str(srt_path),"duration":round(duration,3),"segments":len(results),"elapsed_seconds":round(elapsed,2),"rtf":round(elapsed/duration,4)})
        atomic(out_dir/"manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
    atomic(out_dir/"manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2)); log(f"ALL DONE; manifest={out_dir/'manifest.json'}")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
