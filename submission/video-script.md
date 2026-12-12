# Video script — 2 minutes, English audio, subtitles on

Rules from the bounty page (read them before recording):

- **2 minutes maximum** per video
- **Spoken in English (or Vietnamese) and subtitled.** Arabic audio does not qualify, so
  speak English. If your English feels shaky, keep the lines short and read them off the
  screen: simple and clear scores better than fast and clever.
- Any aspect ratio, being on camera is optional, screen recording is enough
- It must show real work: a demo, a screen recording, code, or a prototype
- They judge: evidence of progress 30%, useful learning 30%, honest reflection 20%,
  clear communication 10%, participation 10%

You can post one video now and add more later. This is video #1.

---

## Before you record

1. Open a terminal in the project folder, font size ~16, dark theme.
2. Run `./demo/demo.sh` once so the output is warm and the commands are in your history.
3. Record the screen (OBS, or your phone pointed at the screen if that is all you have).
4. Speak the lines below. They are written to be said in about 110 seconds.

---

## Shot list

### 0:00 – 0:10 · Hook (screen: your wallet's token list, or the SolGuard table)

> "My Solana wallet had eighteen tokens in it. Fourteen of them could not be sold at any
> price. The wallet still listed every one of them next to my SOL balance, as if they were
> all assets."

### 0:10 – 0:25 · Why (screen: still on the table)

> "They were airdrops. Fake rewards, tokens named after real projects. A wallet shows you a
> list and a number. It never tells you who controls the token, or whether anyone will buy
> it from you."

### 0:25 – 0:55 · Demo, part 1 (screen: run `python3 -m solguard scan <wallet>`)

> "So I built SolGuard. One command, any wallet. It reads the token accounts, then the mint
> accounts, then it asks Jupiter for a real sell route for the exact balance I hold.
>
> Here is the important part: this column is the paper value, and this column is what a
> real route would actually pay me. When those two disagree, the token is a trap."

### 0:55 – 1:15 · Demo, part 2 (screen: run `python3 -m solguard token <mint>`)

> "It also checks who still controls the mint. This token still has its mint authority and
> its freeze authority switched on, which means the creator can print more whenever they
> want, and can freeze my account so I cannot sell. The wallet never showed me that."

### 1:15 – 1:40 · Where I got stuck (screen: the code, or the build log)

> "Two things broke my first version.
>
> First, I trusted the price feed. A token with a price looked safe, until I found tokens
> with a price and no buyer at all. The fix was to stop asking for a price and start asking
> for a quote: an actual route for my actual balance.
>
> Second, my score called an unchecked token 'low risk', because it started at a hundred
> and lost no points. That is the worst answer possible. Now a token I could not measure is
> called unverified, not safe."

### 1:40 – 1:55 · What I learned (screen: back to the summary)

> "If a tool cannot measure something, it should say so. And on Solana the honest question
> is not 'what is this worth', it is 'can I get out'. Those are two different numbers, and
> only one of them is real."

### 1:55 – 2:00 · Close (screen: README or repo page)

> "The code is open, link below. Next: holder concentration, and a bot version that watches
> a wallet for me."

---

## Subtitles

Pick one and do it before posting:

- **CapCut / VN / any editor:** auto-caption, then fix the words. Burn them into the video.
- **YouTube:** upload as unlisted, let it auto-generate subtitles, correct them, then use
  the YouTube link as your entry (the bounty accepts X, YouTube or TikTok videos).

Subtitles must be visible in the video itself, not only as a separate file.

## One more thing

Say the words yourself, in your own voice. The reflection score is for your experience.
If a line does not match what actually happened for you, change it and say what did.
