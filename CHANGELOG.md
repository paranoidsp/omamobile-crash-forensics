# Changelog: crash records

What changes for someone using the phone, newest first. A version is what `pacman -Q` shows (without the
final `-1`). Features raise the middle number, fixes the last.

## 0.1.1 (unreleased)

- New version numbering; nothing else changes from 0.1.0-3.

## 0.1.0-3 (2026-12-21)

- Rebuilt from its own repository; nothing changes on the phone.

## 0.1.0-2 (2026-12-19)

- Writes to storage only around a fault; the rest stays in memory.

## 0.1.0-1 (2026-12-19)

- Keeps a record of kernel and graphics faults and of how each start ended, so a sudden restart can be explained.
