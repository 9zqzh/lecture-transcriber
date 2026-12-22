# teach-me-everything

A skill for Claude that turns **any topic or study material** into an interactive, textbook-style study book: one HTML file that opens on a phone or a PC, with nothing to install.

📖 **[Read a sample book](https://atharva557.github.io/book-library/books/git-github/)**, no install needed, or browse the **[whole library](https://atharva557.github.io/book-library/)**.

[![A Git book with a practice terminal on a laptop, and a chapter of an LLM book on a phone](screenshots/hero.png)](https://atharva557.github.io/book-library/books/git-github/)

Ask for *"a book on how LLMs work"* or upload your notes, slides, syllabus or past papers. Claude asks a few questions first, then writes the book chapter by chapter, checks it and gives you the file.

## What a book has

- **Three explanation levels** on every page: Simple, Detailed, and ELI5 (explain like I'm 5). Readers switch with one tap.
- **Solved examples** with step-by-step solutions, from basic to hard.
- **Interactives**: graphs, sliders, calculators and step-by-step simulations (for example a sorting algorithm you can step through, or a practice Git terminal).
- **Quizzes** after every chapter that explain why each wrong answer is wrong.
- **Flashcards** with spaced repetition, so cards you know come back less often.
- **A one-page recap** of the key points and formulas.
- **Linked chapters**: "Builds on Chapter 3" chips and a topic map.
- **Cited sources** for every fact that needs one.
- **Timed test mode** for exam books, copying your real exam's pattern (sections, marks, negative marking).
- Light and dark mode, progress saved in the browser, and print-friendly pages.

## It asks why you're learning

A book for the night before an exam should not read like a book you read for fun. Claude asks the **purpose** first and writes to suit it:

| Purpose | What changes |
|---|---|
| **Exam** | Exam tips and traps, past-paper style questions, timed test in your exam's pattern, a "Glance sheet" |
| **Course** | Steady, complete coverage with exercises, a "Revision sheet" |
| **Interest** | Friendly explanations and stories, no exam pressure, "Challenge" problems, a "Quick recap" |
| **Work** | Practical tips and real-world cases, "Advanced" problems, a "Cheat sheet" |

Want the one-page summary called something else, like "Formula sheet"? Just ask Claude.

## Three looks

Claude also asks which look you want, and readers can switch later in Settings.

<table>
<tr>
<td width="33%" align="center"><b>Modern</b><br><img src="screenshots/modern.png" alt="Modern look: a chapter opener with a teal chapter tab" width="100%"><br>Clean and modern</td>
<td width="33%" align="center"><b>Notebook</b><br><img src="screenshots/notebook.png" alt="Notebook look: graph paper, a highlighted handwritten title and a sticky note" width="100%"><br>Graph paper, highlighter and sticky notes</td>
<td width="33%" align="center"><b>Library</b><br><img src="screenshots/library.png" alt="Library look: a dark navy page with gold serif headings and a drop cap" width="100%"><br>Classic serif type, always dark</td>
</tr>
</table>

## Install

Reading a book is free: it's a web page, with no account and no Claude needed. Making books needs Claude, and it works on the **Free plan**.

### Claude apps (claude.ai, desktop, mobile)

1. Turn on **Settings → Capabilities → Code execution and file creation**. Skills need it, on every plan.
2. Download `teach-me-everything.zip` from the [latest release](https://github.com/atharva557/teach-me-everything/releases/latest).
3. Go to **Plugins** in the sidebar → **Add** → **Upload plugin**, and pick the zip. (If your app lists skills under Settings → Capabilities instead, upload it there.)
4. Make sure it's switched on.

**On the Free plan**, start with a small book (3 or 4 topics). A full book is a lot of work for Claude, and you may hit your usage limit partway. If you do, come back to the same chat when your limit resets and ask Claude to carry on.

### Claude Code (needs a paid Claude plan or an API account)

Download `teach-me-everything.skill` (or the `.zip`, it's the same file) from the [latest release](https://github.com/atharva557/teach-me-everything/releases/latest) and unzip it into `~/.claude/skills/`, so that you have `~/.claude/skills/teach-me-everything/SKILL.md`.

### Then ask for a book

> Make me a study book on operating system scheduling. I have a university exam next week.

> I'm curious how rockets reach orbit. Make me a book for fun.

> Here are my lecture slides, help me study this.

In the Claude apps, Claude builds the book in its own sandbox: nothing to install on your computer. In Claude Code, you need Python 3.

## Sharing a book

Claude asks where the finished book should go, and you can pick more than one:

- **The HTML file**: one `.html` file to keep, or send on WhatsApp or by email.
- **A link in Claude**, where the app can publish one.
- **A public link on GitHub Pages**, using the skill's script (`scripts/publish_pages.sh`).
- **The open [Study library](https://atharva557.github.io/book-library/)**, where anyone can find and read it. Claude opens a pull request to [book-library](https://github.com/atharva557/book-library) for you. This is only for books written from public sources, not from your course material.

Nothing goes public without a second yes from you, after Claude shows you the exact address.

Each book has a small "Made with teach-me-everything" link in its menu and on its home page, so readers can find the skill. If you would rather not have it, ask Claude to leave it out.

## The Study library

[atharva557.github.io/book-library](https://atharva557.github.io/book-library/) is an open library of books made with this skill, grouped by subject, with search. Read any of them in the browser, or add your own: see its [CONTRIBUTING guide](https://github.com/atharva557/book-library/blob/main/CONTRIBUTING.md), which needs only a browser.

## Privacy

Books have no tracking and no accounts. Progress and flashcard history stay in the reader's own browser.

A book loads two things from the internet when it opens:
- **Fonts** from Google Fonts, for the chosen look. Without internet it falls back to system fonts.
- **Math rendering** (KaTeX) from the jsDelivr CDN. Without internet, formulas show as plain TeX.

For a fully offline book, ask Claude to build it with offline math. That puts KaTeX inside the file, which makes it larger.

## For developers

```
teach-me-everything/
  SKILL.md                 what Claude follows to write a book
  assets/template.html     the book engine (one file: HTML, CSS, JS)
  scripts/build.py         checks the content and builds the book
  scripts/check_book.py    opens every page in a headless browser to catch errors
  scripts/publish_pages.sh publishes a book to GitHub Pages
  references/              intake questions, content format, widgets, subject guides
  examples/                a small sample book
```

A book's content is plain JSON (`book.json` plus one file per chapter) and is checked by `build.py`: broken links, missing citations, wrong answer keys and too few examples are errors, not surprises later.

`check_book.py` is optional and needs Playwright:

```
pip install playwright
python -m playwright install chromium
python scripts/check_book.py path/to/index.html
```

It opens every page at desktop and phone sizes, at every explanation level, and reports JavaScript errors, broken interactives, pages wider than a phone screen, diagram text too small to read, and formulas that failed to render. It also takes a test and checks the results page.

## Note on content

Books are written by AI from the sources it cites. They can contain mistakes. Check anything important against the sources, and only publish books made from material you have the right to share.

## License

MIT. See [LICENSE](LICENSE).
