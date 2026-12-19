# The first-run clips

Four short loops that show how Freefall is used, one per step of the first run: hold and speak, it
acts while you talk, it asks first, escape twice. They are HTML rendered to video with
[HyperFrames](https://hyperframes.heygen.com), drawn with the interface's own sizes, typeface and
colours (the stage is 520 by 512 points, rendered at twice that).

    python3 build.py                                   # writes compositions/*.html and index.html
    npx hyperframes check                              # lint, layout, motion, contrast
    npx hyperframes render -c compositions/hold.html -o renders/hold.es.mp4
    npx hyperframes render -c compositions/hold.en.html -o renders/hold.en.mp4

`build.py` is the source: every scene, its timing and its words in Spanish and English are there.
The rendered files the app and the site use are in `clients/macos/Resources/Onboarding/` and
`site/public/video/`; copy a new render there when a scene changes.
