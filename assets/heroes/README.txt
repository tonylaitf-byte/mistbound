Optional Spine PNG sequence adapter

The game already includes original procedural character artwork.
To use your own exported Spine animation, add transparent PNG frames:

assets/heroes/<hero_id>/idle/0001.png
assets/heroes/<hero_id>/idle/0002.png
assets/heroes/<hero_id>/attack/0001.png
assets/heroes/<hero_id>/attack/0002.png

Hero IDs: knight, ranger, mage, priest, rogue, warden
Frames play at 10 FPS in filename order. Use equal canvas sizes, face right,
and align the feet to the bottom center. The game scales and mirrors them.
Missing animation folders fall back to idle or the built-in artwork.
No Spine editor license or runtime is required to play exported PNG frames.
