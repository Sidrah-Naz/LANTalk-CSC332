# Actual combined LANTalk desktop screenshots

These are original PNGs captured from the running Python/Tk application during the successful automated integration test, on 1 January 2027. The app source revision under test was `ae233b72c2124125f674d27c66c092862b58b36a`, tree `3bb0c321e81fdea1219813d402a04d0343cfbabb`. Environment: one cloud Linux host, Python 3.12/Tk 9, Xvfb display, two real clients and a TLS server communicating over loopback. Accounts Ava_Test and Bo_Test and the test image/avatar are generated test fixtures. The screenshot was taken from the actual application, not Figma. No physical or routed setup is inferred.

`test-results.txt`: the entire test suite passed 160/160, no skips (141.48 s). Reproduce with `LANTALK_UI_PREVIEW=<new-folder> python -m pytest -q tests/test_workspace.py` under a graphical session with the screenshot tool (ImageMagick import on Linux).

- 01–08: sign-in, actual chat, file offer and verified file, contacts, shared avatar profile, group invitation and accepted group.
- 09: actual session activity and security diagnostics, saved network artifacts and performance results viewer, settings.
- 10–12: local media, forward action, loaded history.

Network and performance views read saved historical files. The screenshots are not physical link captures, live loss/delay experiments or evidence of a two-machine demonstration. Collect the actual lab captures separately.
