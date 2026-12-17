# songs

Drop audio files here (mp3/ogg/wav — anything the browser plays), then add a line
to `window.SONGS` in `../index.html`:

```js
window.SONGS = [
  { title: "song title", note: "the line you sent with it", audio: "songs/song.mp3" }
];
```

Each entry becomes a numbered line in the songbook ledger, linked to the audio.
