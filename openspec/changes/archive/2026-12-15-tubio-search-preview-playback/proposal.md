# Proposal

## Why

Tubio search results can only be added to Favourites, which downloads them into the library. To hear a song before deciding to keep it, the user has to add it and remove it again. Discover already plays songs without adding them to the library; search should be able to do the same.

## What Changes

- Each search result gets a Play button that plays the song without adding it to Favourites or any library playlist.
- A temporary "Played from search" panel at the top of the Search tab lists the songs played from search, most recent first. Each row has the usual play/pause, Favourite and Suggest more controls.
- The panel is kept only while it is in use. After the same period of inactivity Discover uses, it and any of its songs not kept elsewhere are removed.
- A song played from search plays once and then stops, unless single-track loop is on.
- Favouriting a song from the panel adds it to Favourites, so it is kept.
- The existing "Add To Favourites" button on search results stays as it is.

## Capabilities

### New Capabilities
- `tubio-search-playback`: playing YouTube search results in Tubio without adding them to the library, the temporary "Played from search" panel, its expiry, and keeping songs from it.

### Modified Capabilities
<!-- None: no existing spec covers Tubio search or Discover. -->

## Impact

- Tubio routes: a new route to play a search result; the shared access check for converting tracks on demand (`/tubio/audio/<crc>/cache`), the Discover seed lookup and favouriting now accept tracks from either temporary playlist.
- Tubio data model: the temporary-playlist helpers in `data_interface.py` become generic over a storage key; the existing cleanup and backup logic already handle any temporary playlist.
- Templates and client code: `search_results.html`, the Search tab in `index.html`, `playlist_components.html` (a `search` panel kind), `player.js` (single-track playback) and `script.js`.
- Configuration: new `TubioConfig` constants for the search playlist; the inactivity period and media rate limit that both temporary playlists share are renamed so they no longer say "surprise".
- No new dependencies, no data migration.
