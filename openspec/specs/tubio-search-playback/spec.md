# tubio-search-playback Specification

## Purpose

Lets Tubio users listen to YouTube search results without adding them to their library, and keep the ones they like.

## Requirements

### Requirement: Play a search result without keeping it
Every search result SHALL have a Play control that plays the song in Tubio's player. Playing a result SHALL NOT add it to Favourites or to any playlist shown in the Playlists tab. A song that isn't on the server yet SHALL be fetched when it is played, with visible progress on its play control.

#### Scenario: Playing a song that isn't in the library
- **WHEN** the user searches and presses Play on a result that isn't in any of their playlists
- **THEN** the song plays in the player, and Favourites and every other playlist are unchanged

#### Scenario: Playing a song that is already in the library
- **WHEN** the user presses Play on a result that is already in one of their playlists
- **THEN** the song plays and the playlist it is in is unchanged

#### Scenario: Song cannot be fetched
- **WHEN** the user presses Play on a result and the song cannot be fetched
- **THEN** an error is shown, nothing plays, and the user's playlists are unchanged

### Requirement: Played from search panel
The Search tab SHALL show a "Played from search" panel listing the songs the user has played from search, most recently played first, holding at most 20 songs. Playing a song already in the panel SHALL move it to the top. The panel SHALL be shown again when the page is reloaded while it is active, and SHALL NOT appear among the user's playlists.

#### Scenario: First song played from search
- **WHEN** the user plays a search result and has no active panel
- **THEN** a "Played from search" panel appears in the Search tab with that song

#### Scenario: Replaying a song
- **WHEN** the user plays a search result that is already in the panel
- **THEN** the song moves to the top of the panel and is not listed twice

#### Scenario: Panel is full
- **WHEN** the panel holds 20 songs and the user plays a new search result
- **THEN** the new song is added at the top and the least recently played song is removed from the panel

#### Scenario: Reload while active
- **WHEN** the user reloads Tubio while the panel is active
- **THEN** the Search tab shows the same panel, and the Playlists tab does not list it

### Requirement: Panel songs can be played, kept and used as seeds
Each song in the panel SHALL offer play/pause, Favourite and Suggest more. Favouriting SHALL add the song to Favourites. Suggest more SHALL build a Discover playlist from the song, as it does for library songs.

#### Scenario: Favouriting a panel song
- **WHEN** the user presses Favourite on a song in the panel
- **THEN** the song is added to Favourites and the button shows it as favourited

#### Scenario: Suggest more from a panel song
- **WHEN** the user presses Suggest more on a song in the panel
- **THEN** Tubio switches to Discover and builds a playlist of songs similar to it

### Requirement: Search playback stops after the song
A song played from search or from the panel SHALL play once and then stop. With single-track loop on, it SHALL repeat. Next and previous SHALL NOT move to another song from the panel.

#### Scenario: Song ends
- **WHEN** a song played from search finishes and single-track loop is off
- **THEN** playback stops and no other song starts

#### Scenario: Single-track loop
- **WHEN** a song played from search finishes and single-track loop is on
- **THEN** the same song plays again

### Requirement: Panel expires when unused
The panel SHALL expire after the same period of inactivity as the Discover playlist. Playing, fetching or favouriting one of its songs SHALL count as activity. When the panel expires it SHALL be removed, together with each of its songs that isn't in one of the user's playlists or another active temporary list.

#### Scenario: Expired panel
- **WHEN** the panel has not been used for longer than the inactivity period
- **THEN** the Search tab no longer shows it, and its songs that weren't kept are removed from the server

#### Scenario: Favourited song survives expiry
- **WHEN** the user favourited a song from the panel and the panel later expires
- **THEN** the song remains in Favourites and still plays

### Requirement: Panel songs are private to their user
A user SHALL be able to play, fetch, favourite or seed Discover only from songs in their own playlists or their own active temporary lists. Requests for other songs SHALL be refused as not found, without changing any data.

#### Scenario: Another user's panel song
- **WHEN** a user requests to fetch or favourite a song that is only in another user's panel
- **THEN** the request is refused as not found and no data changes

#### Scenario: Song from an expired panel
- **WHEN** a user requests to fetch or favourite a song whose panel has expired
- **THEN** the request is refused as not found
