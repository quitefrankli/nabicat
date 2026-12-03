# tubio-offline-playback Specification

## Purpose

Keeps the Tubio tracks a user plays saved on their device, so the already-open Tubio page can keep playing them without a network connection.

## Requirements

### Requirement: Played tracks are saved on the device
When a track starts playing in Tubio and the device has an online connection, the whole track SHALL be saved on the device in the background, without any action from the user and without interrupting playback. This applies to tracks from every playlist kind.

#### Scenario: Track saved after it starts playing
- **WHEN** the user plays a track that isn't saved, while online
- **THEN** playback starts as before, and once the background save finishes the track is saved on the device

#### Scenario: Already-saved track
- **WHEN** the user plays a track that is already saved
- **THEN** it plays from the device and isn't downloaded again

### Requirement: Saved tracks play offline in an open page
While the device is offline, a saved track SHALL play from the device in an already-loaded Tubio page, with seeking, playback trims and auto-advance working as they do online. Loading the Tubio page with no network isn't required.

#### Scenario: Play a saved track offline
- **WHEN** the Tubio page is open, the network is lost, and the user plays a saved track
- **THEN** the track plays from the start of its trim and can be seeked anywhere within it

### Requirement: Unsaved tracks are skipped while offline
While the device is offline, the player SHALL skip tracks that aren't saved instead of stalling. It SHALL continue with the next saved track in the queue and tell the user that unsaved tracks were skipped. If no track in the queue is saved, playback SHALL stop and the user SHALL be told why.

#### Scenario: Next track is not saved
- **WHEN** a saved track ends offline and the next track in the queue isn't saved
- **THEN** the player moves on to the next saved track and shows a message that it skipped tracks not available offline

#### Scenario: No saved tracks left
- **WHEN** the user plays a playlist offline and none of its tracks are saved
- **THEN** nothing plays, and the user is told that no tracks in it are available offline

### Requirement: Offline availability is visible
Each track listed in the Tubio library SHALL show whether it is saved on the device, and this marker SHALL update without a page reload when a track is saved or removed.

#### Scenario: Marker appears after saving
- **WHEN** a background save of a track finishes
- **THEN** that track shows as available offline in every list where it appears on the page

### Requirement: Offline storage has a fixed budget
Saved tracks SHALL NOT exceed the device's offline storage budget. When saving a track would exceed the budget, the track SHALL NOT be saved, nothing already saved SHALL be removed automatically, and playback SHALL continue by streaming.

#### Scenario: Budget full
- **WHEN** a track starts playing online and saving it would exceed the budget
- **THEN** it streams normally, isn't saved, and stays marked as not available offline

### Requirement: Storage usage and clearing
Tubio SHALL show how much storage saved tracks use, compared with the budget. It SHALL provide a control that removes all saved tracks after the user confirms.

#### Scenario: Clear saved tracks
- **WHEN** the user confirms clearing saved tracks
- **THEN** all saved tracks are removed from the device, the usage shows zero, and no track is marked as available offline

### Requirement: Saved copies stay consistent with the library
A track's saved copy SHALL be removed when the user resyncs or deletes that track, so the device never plays outdated audio. Logging out SHALL remove all saved tracks from the device.

#### Scenario: Resynced track
- **WHEN** the user resyncs a saved track
- **THEN** its saved copy is removed, and the next time it plays online the new audio is saved

#### Scenario: Logout
- **WHEN** the user logs out
- **THEN** no saved tracks remain on the device

### Requirement: Graceful fallback without offline support
On browsers where saving to the device isn't available, Tubio SHALL stream as before, with no errors shown and no offline markers or storage controls.

#### Scenario: Unsupported browser
- **WHEN** Tubio is used in a browser without service-worker support
- **THEN** playback works by streaming and the offline controls are hidden
