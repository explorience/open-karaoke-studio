# Open Karaoke for phones

The guest's side of Open Karaoke Studio as a phone app, built with Expo and React Native. Guests
scan the code on the TV, pick or add songs, and control the mix while they sing. It talks to the
same server as the web app, over the same REST endpoints and the same two WebSockets.

There is no sign-in and nothing for the host here. Hosting stays in the web app.

## Run it

You need [Expo Go](https://expo.dev/go) on the phone, and a karaoke session open on a TV or browser.

```bash
cd mobile
pnpm install
pnpm start      # then scan the QR code in the terminal with your phone
```

1. The phone and the computer have to be on the same Wi-Fi.
2. Open the stage at the computer's **network address** (`http://192.168.1.20:5193`), not
   `localhost`. The code on the TV contains that address, and a phone can't reach `localhost`.
3. Scan the TV's code in the app, or type the four letters and the address.

`pnpm android` opens the app in an Android emulator. From there, the computer is `10.0.2.2`, so
the address to type is `10.0.2.2:5193`.

Expo Go runs one Expo SDK version at a time. This app is on **SDK 58**. If your phone's Expo Go is
newer, install the [matching version](https://expo.dev/go) (Android only), or upgrade the project.

Settings are optional; see [`.env.example`](.env.example).

## How it shares code with the web app

Hooks, types, sockets and helpers come straight from `../frontend/src`. Nothing is copied. The
screens and components are this app's own.

- **`@/x` is `src/x` if this app has it, otherwise `../frontend/src/x`.** A shared hook that imports
  `@/stores/sessionStore` gets this app's version here and the web app's version there.
- **`@web/x` is always the web app's file.** Use it when this app's version builds on the web's.
- **`sonner`** is `src/lib/toast.ts`.
- Packages always come from this folder's `node_modules`.

[`resolveShared.js`](resolveShared.js) holds these rules for Metro and Jest. `tsconfig.json`
repeats them for TypeScript.

Two things follow from this:

- A shared file can't use the browser (`window`, `import.meta.env`, the DOM) unless this app has
  its own version of it.
- A shared file has to import a replaced module with `@/`. A relative import would load the web
  app's copy as well, and the app would have two stores that don't know of each other.
  `test/sharedCode.test.ts` fails when that happens.

## What differs from the web app

- **The server's address** comes from the TV's code, and is remembered.
- **Playback stays on the TV.** `useKaraokePlayerStore` here is only a remote control.
- **The session's device id** is what proves this phone is a member, so it's kept in the phone's
  secure storage.
- **Coming back from the background** checks that the socket still answers, and reconnects if not.
- **iPhones ask for `format=m4a`** when previewing a song from YouTube, since they can't play WebM.

## Checks

```bash
pnpm type-check
pnpm lint:check
pnpm format:check
pnpm test
npx expo-doctor
npx expo export --platform all --output-dir /tmp/karaoke-export   # fails on browser-only imports
```

Only add packages that work in Expo Go, and add them with `npx expo install`, which picks the
version that matches the SDK.
