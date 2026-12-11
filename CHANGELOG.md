# Changelog

## 1.5.6 · 11 December 2026

### Fixed

- After a failed spectrum transfer, the app discards delayed serial data, waits for the line to become quiet and rechecks the analyzer identity before sending the next command. This keeps late blocks or fragments within the recovery window out of the next capture.
- After a serial connection fails, the app closes the old session and makes up to three attempts on the same COM port. It verifies the analyzer model and restores the previous Live or Pause selection. Failed attempts end with a warning. Commands queued before the failure are discarded.
- On the HM5014-2 and HM5530, disconnect checks that the analyzer reports local control (`KL0`) before reporting success. The app closes the port and warns if local control cannot be confirmed.

## 1.5.5 · 11 December 2026

### Fixed

- On the HM5014-2, changes to settings locked by Average or Max Hold, including span and center frequency, now return to trace A and confirm that the detector has stopped before applying the change. The app then restores the selected mode and starts a fresh accumulation. The graphical controls and serial console use the same sequence.

## 1.5.4 · 11 December 2026

### Fixed

- Marker movements redraw only the cursor overlays. Fresh traces reuse the static grid, reducing the work Tk does while Live acquisition runs.
- Transient capture and command failures preserve the user's Live selection. Acquisition can recover after a successful status read, while an explicit Pause still stops automatic captures.
- Refreshing the live trace updates the plot and its readouts without refreshing every instrument control.
- A partial binary response can be discarded after one second without serial data. The next capture can proceed without waiting out the entire transfer deadline. Trace validation still applies to every accepted frame.
- On the HM5014-2, changing trace mode through the serial console now follows the same Average and Max Hold detector controls as the graphical interface.
