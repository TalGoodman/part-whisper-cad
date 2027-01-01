# Security

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.0 (in development, not released yet) | yes, as the newest state of the branch `main` |

## Report a problem privately

Please do not open a public issue for a security problem.

Use GitHub's private vulnerability reporting: open the
[Security tab](https://github.com/TalGoodman/part-whisper-cad/security) of the project and press
**Report a vulnerability**. You need a GitHub account. Only you and the maintainers can read the
report.

Please write what happens, the steps to repeat it, your system, and what an attacker could do with it.
Never include a real API key.

## What PartWhisper does to stay local

PartWhisper is a program for one person on their own computer. It is not made to be put on a network
or on the internet.

- It listens on `127.0.0.1` only, so other computers can't connect to it.
- It refuses requests that other websites send through your browser. It checks the `Host`, `Origin`
  and `Sec-Fetch-Site` headers, accepts only JSON in requests that send data, and limits their size.
- Its page loads nothing from other websites.
- It has no telemetry. Your descriptions leave your computer only when you chat with an AI service
  that you set up (other than a local model), or when you choose to send feedback.
- The AI never writes code that runs. It fills in structured data (a "recipe"), which is checked
  against a strict format. Formulas are read by a small reader that does not use `eval`.
- The 3D and stress calculations run in separate processes with a time limit and a memory limit.
- API keys are kept in the password store of your computer, or read from environment variables. They
  are never sent back to the browser. A key is stored together with the address of its service and
  only sent there, and never over plain `http` to an address on the internet.

## What it does not protect against

- There is no password. Any program that runs on your computer can talk to PartWhisper while it runs.
- A downloaded CadQuery script is a Python program. Read a script before you run it, especially one
  that somebody else sent you.
