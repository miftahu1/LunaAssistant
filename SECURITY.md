# Security Policy

## Supported versions

Only the latest release on the default branch receives security fixes.

## Reporting a vulnerability

Please **don't** open a public issue for a security problem. Report it privately instead, using
GitHub's **Security → Report a vulnerability** button on the repository, or by email to
miftahulhussain43@gmail.com. We will acknowledge
your report, look into it, and keep you updated.

What counts as a security problem for Luna:

- Anything that lets a website, a file, or another person run code on the user's computer
  through Luna.
- Anything that sends your microphone audio, notes, settings or logs somewhere you didn't
  expect.
- Problems with how Luna changes the system: autostart entries, closing apps, or running programs.

## Things to know

Luna is a desktop program, not a network service. A few areas deserve care:

- **Microphone**: Luna listens while it is running, and sends speech to Google's speech service
  to be recognised. Stop her with "stop listening" or quit her when you don't want that.
- **Custom apps** in `config.json` run the programs you configure, so only add programs you trust.
- **Start with Windows** writes a single entry to your user's `Run` registry key, and removes it
  when you turn the option off.
- **Voice downloads** come from the official kokoro-onnx GitHub release. At the moment Luna does
  not check the files' checksums. Adding checksum checks is a welcome improvement.
