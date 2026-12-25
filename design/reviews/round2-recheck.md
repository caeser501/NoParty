# Fusion round 2 recheck (creative-director + QA)

Rechecked captures: `design/implementation-captures/fusion/` (latest),
`design/implementation-captures/classic/` (native Windows classic evidence).

## Fixed and re-verified

- Team boxes use one shared painter (`theme.paint_fusion_team_box`) for
  onboarding, buzzer test, display score cards and host cards. Corners show
  the offset shadow step, not filled black corners.
- Editor grid cells and colored category headers have one hard shadow (the
  dialog shadow filter only decorates `QDialogButtonBox` buttons), headers are
  46px minimum and text is unclipped.
- Dialog buttons get a real hard offset shadow on right and bottom; button-box
  spacing and margins prevent clipping. Checkboxes now use an ink-bordered
  square indicator; game-settings spinboxes align in one column.
- Editor Multiplier is a narrow styled spinbox beside Board name.
- Web buzzer join select has a bordered white arrow cell with ink triangle.
- Host header: fusion stage combo is yellow, Room is an ink chip, board stage
  labels read `Board N of M - name`.
- Host dead void removed, player online markers are mint square swatches,
  final submitted text matches TV (`0 / 3 submitted`).
- Hidden BOOST and media questions clear the stage sticker; rapid out-to-in
  sticker reversal works.
- Global copy rule: zero U+2014 em dashes remain in repo text files and a
  guard test enforces it.
- Classic theme: native Windows before/after capture check shows identical
  board, final, editor and onboarding screens (welcome/start/host differ only
  in random room code/QR and the intentional dash copy change; question text
  auto-fit changed with the copy). See `classic-regression-2.md`.

## Remaining low-priority / runtime-only checks

- Board category header text sizes still auto-fit per cell; long names shrink
  independently. Cosmetic only.
- Welcome URL port `:0` and `Connecting...` in the web-buzzer preview are
  capture-harness states; verify with a live server / live phone.
- Motion frames (page transitions, sticker overshoot, buzzer light flash) need
  real Windows backend recording; still captures only so far.
- Windows bundle `dist/` predates the new fonts/icons and needs a rebuild
  before release smoke tests.

Suite: 303 passed.
