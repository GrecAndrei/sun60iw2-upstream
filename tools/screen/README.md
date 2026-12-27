# See the board's screen on the laptop over Wi-Fi

`a733-view` opens the board's desktop in a window, with keyboard and mouse.
No monitor or capture card is needed; the desktop runs on a virtual screen.

| File | Runs on | What it does |
| --- | --- | --- |
| `a733-view` | laptop | starts everything, one SSH connection |
| `a733-window.c` | laptop | shows the video, sends keyboard and mouse |
| `a733-cast.c` | board | lets the compositor draw into the H.264 encoder's buffers and sends the result |
| `a733-screen` | board | the desktop on a virtual screen, with a VNC server on localhost |

Keyboard and mouse go through the VNC server. `a733-view vnc` uses it for the
picture too, for kernels without the encoder.

Build with `SYSROOT=../../../../artifacts/mesa/sysroot ./build.sh out`, then copy `a733-cast` and `a733-screen` to
`/usr/local/bin` on the board, and `a733-window` and `a733-view` to
`~/.local/bin` on the laptop.

Measured on 2026-12-28 at 1920x1080, from sending a key to the decoded picture
on the laptop, 24 changes, Wi-Fi ping 3 ms:

| Way | Delay (median) | CPU on the board |
| --- | --- | --- |
| `wf-recorder` with the encoder | 158 ms | one core |
| `a733-cast` | 35 ms | too little to show in `top` |

The two protocol files are copies from wlr-protocols and wayland-protocols,
with their own licence texts.
