# Teams for Linux Notifications

Your next Teams meeting shows on the bar and counts down until it starts. Turn on the reminder and a card pops up on your screen when it is time, so you can join, ask to be reminded again in a few minutes, or dismiss it.

![Preview](preview.png)

## Prerequisites

**[Teams for Linux](https://github.com/IsmaelMartinez/teams-for-linux) 2.20 or newer**, signed in and running.

## Install

```bash
omarchy plugin add https://github.com/zakkoo/teams-for-linux-notifications.git --enable
```

## Keep your status while away

Teams for Linux 2.32.1 and newer switch you to Appear away after five idle minutes on Hyprland. Settings & connection → Keep my Teams status while I am away stops that: Available stays Available, and a Busy or Do not disturb you set stays too.

Turning it on adds two keys to the Teams for Linux config (a backup is kept) and keeps a one-word state file in your runtime directory. Restart Teams for Linux once afterwards. It works with the native package only. Turning it off removes both keys and the file; restart Teams for Linux and automatic Away is back.

## Quit or re-enable

Settings & connection → Quit plugin takes the widget off the bar. Put it back with:

```bash
omarchy plugin enable io.github.zakkoo.teams-for-linux-notifications
```
