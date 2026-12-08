# Contributing to Luna

Thank you for wanting to help! Luna is a small, friendly project, and every kind of contribution
is welcome: bug reports, ideas, documentation, new commands, better animations, new art, and
code.

Please be kind. All participants follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Report a bug**: open an issue with the bug report template. Include your Windows version,
  your Python version and the relevant lines of `~/.luna/luna.log`. Remove private words first.
- **Suggest a feature**: open an issue describing what you'd like Luna to do and why.
- **Add a command**: this is a great first contribution. See below.
- **Improve the docs**: typos, clearer steps and translations of the README are all useful.

## Set up a development environment

```
git clone <repository-url>
cd Luna
python -m venv .venv
.venv\Scripts\activate          (on macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python main.py --debug
```

Run the tests before you open a pull request:

```
python tests/run_all.py
```

## Add a new voice command

Commands are a table of patterns in `commands.py`. Each pattern is a regular expression. The
first matching rule wins.

1. Add a rule to `Brain._rules()`. Put more specific rules above more general ones.
2. Write a handler method `k_yourthing(self, t, m, raw)`. It returns a `Result` with what Luna
   should say and her mood, or `None` to let the next rule try.
3. Add a test in `tests/test_brain.py` that checks what she says.
4. Mention the command in the README under "What you can say".

Keep handlers quick. Anything that needs the internet should go in `web_info.py` and return a
clear reason on failure, so Luna can tell you what went wrong.

## Style

- Python 3.11+. Keep the code plain and readable; comments explain *why*, not *what*.
- Keep Qt code (`main.py`, `overlay.py`) separate from logic that can be tested without a screen
  (`commands.py`, `web_info.py`, `system_ops.py`).
- Don't add a new dependency unless it is really needed. Mention it in your pull request.
- Don't commit personal data: settings, notes, logs, voice files or screenshots of your desktop.

## Artwork

Luna's current artwork is not MIT licensed (see `THIRD_PARTY_NOTICES.md`). If you contribute
new art, make sure you own it, and say in the pull request that you release it under the same
terms you want it used on. Please check with the maintainers first if you're unsure. You can reach the author at
miftahulhussain43@gmail.com.

## Pull requests

1. Fork the repository and create a branch for your change.
2. Keep each pull request to one change. Describe what changed and how you tested it.
3. Make sure `python tests/run_all.py` passes.
4. Open the pull request. A maintainer will review it as soon as they can.

Thank you for helping make Luna better!
