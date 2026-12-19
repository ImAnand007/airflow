"""Writes the four onboarding scenes from one set of pieces, so they stay one design.

    python build.py        # rewrites compositions/*.html and index.html

The numbers are the interface's own (clients/macos, in points): the stage is 520 by 514, its content
centred in what is left above the pill, so a key is at 171 and a window at 73 or 118. It is drawn
and scaled by two, so a video is 1040 by 1028 and sits in the first-run window's stage as it is.
"""
import json

W, H = 1040, 1028
INK, MUTED, GREEN, RED, ORANGE = "#1C1B1A", "#5F5A54", "#1F6B3A", "#A3341B", "#E8742A"
CLOUD = ('<svg width="{w}" height="{h}" viewBox="0 0 64 44"><defs><linearGradient id="{id}" x1="0" y1="0" x2="1" y2="1">'
         '<stop offset="0" stop-color="#FFC98F"/><stop offset="0.55" stop-color="#FF8A3D"/><stop offset="1" stop-color="#F58FB0"/></linearGradient></defs>'
         '<path fill="url(#{id})" d="M17 42a13 13 0 0 1-2.2-25.8A18 18 0 0 1 49.5 14 14 14 0 0 1 48 42z"/></svg>')
CHECK = f'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="{GREEN}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
ARROW = f'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="{MUTED}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3l14 8-6 2-2 6z"/></svg>'
SQUARE = f'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="{RED}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2.5"/></svg>'

CSS = """
@font-face { font-family: "Figtree"; src: url("assets/fonts/Figtree-Variable.ttf"); font-weight: 300 900; }
#root { position: absolute; inset: 0; background: #F1F0EE; overflow: hidden; font-family: "Figtree", sans-serif; color: %(ink)s; }
.stage { position: absolute; left: 0; top: 0; width: 520px; height: 514px; transform: scale(2); transform-origin: 0 0; }
.layer { position: absolute; left: 0; right: 0; display: flex; justify-content: center; align-items: center; }
.key { min-width: 104px; height: 64px; box-sizing: border-box; padding: 0 18px; border-radius: 16px; display: flex; align-items: center; justify-content: center;
       font-size: 15px; font-weight: 600; background: rgba(255,255,255,0.92); border: 1px solid rgba(30,25,20,0.14); box-shadow: 0 3px 0 rgba(30,25,20,0.16); }
.hint { font-size: 13px; color: %(muted)s; white-space: nowrap; }
.pill { position: relative; overflow: hidden; height: 44px; box-sizing: border-box; border-radius: 22px; background: rgba(255,255,255,0.86);
        border: 1px solid rgba(255,255,255,0.95); box-shadow: 0 10px 30px rgba(30,25,20,0.12), 0 0 0 0.5px rgba(30,25,20,0.12); font-size: 14px; line-height: 1.35; }
.row { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; gap: 10px; white-space: nowrap; }
.aura { position: absolute; left: 50%%; top: 50%%; width: 170px; height: 116px; margin: -58px 0 0 -85px; border-radius: 50%%; filter: blur(9px);
        background: radial-gradient(closest-side, rgba(255,138,61,0.66), rgba(245,143,176,0.42) 52%%, rgba(196,181,253,0.22) 78%%, rgba(196,181,253,0) 100%%); }
.word { display: inline-block; white-space: pre; font-weight: 500; }
.window { width: 400px; height: 214px; box-sizing: border-box; border-radius: 16px; background: rgba(255,255,255,0.9); border: 1px solid rgba(30,25,20,0.08);
          box-shadow: 0 14px 34px rgba(30,25,20,0.08); overflow: hidden; position: relative; }
.bar { height: 34px; display: flex; align-items: center; padding: 0 12px; border-bottom: 1px solid rgba(30,25,20,0.07); }
.address { flex: 1; height: 18px; border-radius: 9px; background: rgba(30,25,20,0.06); position: relative; font-size: 11.5px; color: %(muted)s; }
.address span { position: absolute; left: 10px; top: 2px; white-space: nowrap; }
.body { position: absolute; left: 20px; right: 20px; top: 52px; display: flex; flex-direction: column; gap: 10px; }
.line { height: 9px; border-radius: 5px; background: rgba(30,25,20,0.10); }
.muted { color: %(muted)s; }
.small { font-size: 12.5px; color: %(muted)s; }
.btn { height: 44px; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-size: 14px; font-weight: 600; flex: 1; }
.dark { background: %(ink)s; color: #FFFFFF; }
.light { background: rgba(255,255,255,0.7); border: 1px solid rgba(30,25,20,0.16); font-weight: 500; }
.ring { position: absolute; box-sizing: border-box; border-radius: 11px; border: 1.5px solid %(orange)s; box-shadow: 0 0 0 4px rgba(232,116,42,0.14); }
""" % {"ink": INK, "muted": MUTED, "orange": ORANGE}


def cloud(prefix, w=22):
    return CLOUD.format(w=w, h=round(w * 44 / 64), id=prefix + "-cg")


def words(prefix, names):
    return "".join(f'<span class="word" id="{prefix}-{n}" data-var-text="{n}"></span>' for n in names)


def word_in(prefix, names, start, gap):
    return "\n".join(f'tl.fromTo("#{prefix}-{n}", {{opacity: 0, y: 10, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.55, ease: "power3.out"}}, {round(start + i * gap, 3)});'
                     for i, n in enumerate(names))


def speak(prefix, start, end, peaks):
    """The aura between two times: it opens, follows the given loudness, and closes."""
    out = [f'tl.fromTo("#{prefix}-aura", {{scaleX: 0.15, opacity: 0}}, {{scaleX: {peaks[0]}, opacity: 1, duration: 0.22, ease: "power2.out"}}, {start});']
    step = (end - start - 0.22 - 0.25) / max(len(peaks) - 1, 1)
    for i, level in enumerate(peaks[1:]):
        out.append(f'tl.to("#{prefix}-aura", {{scaleX: {level}, duration: {round(step, 3)}, ease: "sine.inOut"}}, {round(start + 0.22 + i * step, 3)});')
    out.append(f'tl.to("#{prefix}-aura", {{scaleX: 0.15, opacity: 0, duration: 0.25, ease: "power2.in"}}, {round(end - 0.25, 3)});')
    return "\n".join(out)


def press(selector, at, hold):
    return (f'tl.to("{selector}", {{y: 3, boxShadow: "0 0px 0 rgba(30,25,20,0.16)", duration: 0.08, ease: "power2.out"}}, {at});\n'
            f'tl.to("{selector}", {{y: 0, boxShadow: "0 3px 0 rgba(30,25,20,0.16)", duration: 0.14, ease: "power2.out"}}, {round(at + hold, 3)});')


def swap(out_sel, in_sel, at):
    return (f'tl.to("{out_sel}", {{opacity: 0, filter: "blur(4px)", duration: 0.16, ease: "power2.in"}}, {at});\n'
            f'tl.fromTo("{in_sel}", {{opacity: 0, y: 8, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.4, ease: "power3.out"}}, {round(at + 0.12, 3)});')


def back(out_sel, in_sel, at):
    """The last half second: back to how the scene began, so the video loops."""
    return (f'tl.to("{out_sel}", {{opacity: 0, filter: "blur(4px)", duration: 0.2, ease: "power2.in"}}, {at});\n'
            f'tl.to("{in_sel}", {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.3, ease: "power2.out"}}, {round(at + 0.18, 3)});')


def scene(name, duration, variables, markup, script):
    declared = json.dumps([{"id": k, "type": "string", "label": k, "default": v} for k, v in variables.items()], ensure_ascii=False)
    return f'''<template>
  <style>{CSS}</style>
  <div id="root" data-composition-id="{name}" data-width="{W}" data-height="{H}" data-start="0" data-duration="{duration}"
       data-composition-variables='{declared.replace("'", "&#39;")}'>
    <div class="stage">
{markup}
    </div>
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
{script}
    tl.to({{}}, {{ duration: 0.001 }}, {duration - 0.001});
    window.__timelines["{name}"] = tl;
  </script>
</template>
'''


SCENES = {}

# 1. Hold and speak.
p = "hold"
SCENES[p] = (6.0, {"key": "⌥ option", "hint_a": "Mantené apretado", "hint_b": "Soltá cuando termines", "hint_c": "Eso es todo.", "idle": "Mantené ⌥ para hablar",
                   "w1": "hola, ", "w2": "¿me ", "w3": "escuchás ", "w4": "bien?", "done": "Te escucho."},
f'''      <div class="layer" style="top: 171px"><div class="key" id="{p}-key" data-var-text="key"></div></div>
      <div class="layer" style="top: 261px; height: 18px">
        <div class="hint" id="{p}-hint-a" data-var-text="hint_a" style="position: absolute"></div>
        <div class="hint" id="{p}-hint-b" data-var-text="hint_b" style="position: absolute; opacity: 0"></div>
        <div class="hint" id="{p}-hint-c" data-var-text="hint_c" style="position: absolute; opacity: 0"></div>
      </div>
      <div class="layer" style="bottom: 28px"><div class="pill" id="{p}-pill" style="width: 250px">
        <div class="aura" id="{p}-aura" style="opacity: 0"></div>
        <div class="row" id="{p}-idle">{cloud(p)}<span class="muted" data-var-text="idle"></span></div>
        <div class="row" id="{p}-said" style="gap: 0">{words(p, ["w1", "w2", "w3", "w4"])}</div>
        <div class="row" id="{p}-done" style="opacity: 0">{CHECK}<span data-var-text="done"></span></div>
      </div></div>''',
"\n".join([f'gsap.set("#{p}-w1, #{p}-w2, #{p}-w3, #{p}-w4", {{opacity: 0}});',
           press(f"#{p}-key", 0.7, 2.9), swap(f"#{p}-hint-a", f"#{p}-hint-b", 0.75),
           f'tl.to("#{p}-idle", {{opacity: 0, filter: "blur(4px)", duration: 0.16, ease: "power2.in"}}, 0.75);',
           speak(p, 0.8, 3.75, [0.7, 1.25, 0.6, 1.45, 0.9, 1.5, 0.7, 1.2, 0.5]),
           word_in(p, ["w1", "w2", "w3", "w4"], 1.0, 0.36),
           f'tl.to("#{p}-said", {{opacity: 0, filter: "blur(4px)", duration: 0.18, ease: "power2.in"}}, 3.62);',
           swap(f"#{p}-hint-b", f"#{p}-hint-c", 3.7),
           f'tl.fromTo("#{p}-done", {{opacity: 0, y: 8, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.4, ease: "power3.out"}}, 3.86);',
           back(f"#{p}-done", f"#{p}-idle", 5.4), back(f"#{p}-hint-c", f"#{p}-hint-a", 5.4)]))

# 2. It acts while you talk.
p = "act"
SCENES[p] = (7.5, {"key": "⌥ option", "hint": "Mantené apretado y decilo", "idle": "Decí: «abrí Wikipedia»", "w1": "abrí ", "w2": "Wikipedia", "done": "Abrí Wikipedia · 0,4 s",
                   "tab": "Nueva pestaña", "site": "es.wikipedia.org", "title": "Wikipedia", "sub": "La enciclopedia libre"},
f'''      <div class="layer" style="top: 73px"><div class="window">
        <div class="bar"><div class="address"><span id="{p}-tab" data-var-text="tab"></span><span id="{p}-site" data-var-text="site" style="opacity: 0"></span></div></div>
        <div class="body" id="{p}-empty"><div class="line" style="width: 46%"></div><div class="line" style="width: 82%"></div><div class="line" style="width: 70%"></div></div>
        <div class="body" id="{p}-page" style="opacity: 0"><div style="font-size: 19px; font-weight: 600; letter-spacing: -0.01em" data-var-text="title"></div>
          <div class="small" data-var-text="sub"></div><div class="line" style="width: 92%; margin-top: 6px"></div><div class="line" style="width: 78%"></div><div class="line" style="width: 86%"></div></div>
      </div></div>
      <div class="layer" style="top: 313px; gap: 14px"><div class="key" id="{p}-key" data-var-text="key"></div><div class="hint" data-var-text="hint" style="width: 200px; white-space: normal"></div></div>
      <div class="layer" style="bottom: 28px"><div class="pill" id="{p}-pill" style="width: 270px">
        <div class="aura" id="{p}-aura" style="opacity: 0"></div>
        <div class="row" id="{p}-idle">{cloud(p)}<span class="muted" data-var-text="idle"></span></div>
        <div class="row" id="{p}-said" style="gap: 0">{words(p, ["w1", "w2"])}</div>
        <div class="row" id="{p}-done" style="opacity: 0">{CHECK}<span data-var-text="done"></span></div>
      </div></div>''',
"\n".join([f'gsap.set("#{p}-w1, #{p}-w2", {{opacity: 0}});',
           press(f"#{p}-key", 0.6, 2.0),
           f'tl.to("#{p}-idle", {{opacity: 0, filter: "blur(4px)", duration: 0.16, ease: "power2.in"}}, 0.65);',
           speak(p, 0.7, 2.75, [0.8, 1.4, 0.7, 1.5, 0.9, 1.3, 0.6]),
           word_in(p, ["w1", "w2"], 0.95, 0.42),
           # the page arrives while the key is still down: it does not wait for the end of the sentence
           swap(f"#{p}-tab", f"#{p}-site", 1.75), swap(f"#{p}-empty", f"#{p}-page", 1.85),
           f'tl.to("#{p}-said", {{opacity: 0, filter: "blur(4px)", duration: 0.18, ease: "power2.in"}}, 2.62);',
           f'tl.fromTo("#{p}-done", {{opacity: 0, y: 8, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.4, ease: "power3.out"}}, 2.84);',
           back(f"#{p}-done", f"#{p}-idle", 6.9), back(f"#{p}-site", f"#{p}-tab", 6.9), back(f"#{p}-page", f"#{p}-empty", 6.9)]))

# 3. It asks first.
p = "ask"
SCENES[p] = (7.5, {"to": "Para: equipo@ejemplo.com", "send": "Enviar", "w1": "mandá ", "w2": "el ", "w3": "correo", "question": "¿Envío esto?",
                   "about": "Botón «Enviar» de este correo", "yes": "Sí", "no": "No", "done": "No envié nada.", "idle": "Mantené ⌥ para hablar"},
f'''      <div class="layer" style="top: 118px"><div class="window">
        <div class="bar"><div class="address"></div></div>
        <div class="body"><div class="small" data-var-text="to"></div><div class="line" style="width: 88%"></div><div class="line" style="width: 64%"></div></div>
        <div style="position: absolute; right: 20px; bottom: 18px; height: 32px; padding: 0 14px; border-radius: 9px; display: flex; align-items: center; font-size: 13px; font-weight: 600; border: 1px solid rgba(30,25,20,0.14)" data-var-text="send"></div>
        <div class="ring" id="{p}-ring" style="right: 14px; bottom: 12px; width: 82px; height: 44px; opacity: 0"></div>
      </div></div>
      <div class="layer" style="bottom: 28px"><div class="pill" id="{p}-pill" style="width: 250px">
        <div class="aura" id="{p}-aura" style="opacity: 0"></div>
        <div class="row" id="{p}-idle">{cloud(p)}<span class="muted" data-var-text="idle"></span></div>
        <div class="row" id="{p}-said" style="gap: 0">{words(p, ["w1", "w2", "w3"])}</div>
        <div class="row" id="{p}-done" style="opacity: 0">{CHECK}<span data-var-text="done"></span></div>
      </div></div>
      <div class="layer" style="bottom: 28px"><div id="{p}-card" style="opacity: 0; width: 280px; box-sizing: border-box; padding: 14px 14px 12px; border-radius: 20px; background: rgba(255,255,255,0.94); border: 1px solid rgba(255,255,255,0.95); box-shadow: 0 10px 30px rgba(30,25,20,0.14), 0 0 0 0.5px rgba(30,25,20,0.12); display: flex; flex-direction: column; gap: 10px">
        <div style="font-size: 15px; font-weight: 600" data-var-text="question"></div><div class="small" style="font-size: 13px" data-var-text="about"></div>
        <div style="display: flex; gap: 8px"><div class="btn dark" data-var-text="yes"></div><div class="btn light" id="{p}-no" data-var-text="no"></div></div>
      </div></div>''',
"\n".join([f'gsap.set("#{p}-w1, #{p}-w2, #{p}-w3", {{opacity: 0}});',
           f'tl.to("#{p}-idle", {{opacity: 0, filter: "blur(4px)", duration: 0.16, ease: "power2.in"}}, 0.45);',
           speak(p, 0.5, 2.1, [0.8, 1.4, 0.7, 1.3, 0.6]), word_in(p, ["w1", "w2", "w3"], 0.7, 0.34),
           f'tl.fromTo("#{p}-ring", {{opacity: 0, scale: 1.12}}, {{opacity: 1, scale: 1, duration: 0.3, ease: "power3.out"}}, 1.9);',
           f'tl.to("#{p}-pill", {{opacity: 0, scale: 0.96, duration: 0.16, ease: "power2.in"}}, 2.15);',
           f'tl.fromTo("#{p}-card", {{opacity: 0, y: 14, scale: 0.94}}, {{opacity: 1, y: 0, scale: 1, duration: 0.42, ease: "back.out(1.3)"}}, 2.25);',
           f'tl.to("#{p}-no", {{scale: 0.95, backgroundColor: "rgba(30,25,20,0.10)", duration: 0.09, ease: "power2.out"}}, 4.2);',
           f'tl.to("#{p}-no", {{scale: 1, duration: 0.14, ease: "power2.out"}}, 4.32);',
           f'tl.to("#{p}-card", {{opacity: 0, y: 8, scale: 0.96, duration: 0.2, ease: "power2.in"}}, 4.46);',
           f'tl.to("#{p}-ring", {{opacity: 0, duration: 0.2, ease: "power2.in"}}, 4.46);',
           f'tl.set("#{p}-said", {{opacity: 0}}, 4.5);',
           f'tl.to("#{p}-pill", {{opacity: 1, scale: 1, duration: 0.3, ease: "power3.out"}}, 4.62);',
           f'tl.fromTo("#{p}-done", {{opacity: 0, y: 8, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.4, ease: "power3.out"}}, 4.7);',
           back(f"#{p}-done", f"#{p}-idle", 6.9),
           f'tl.set("#{p}-no", {{backgroundColor: "rgba(255,255,255,0.7)"}}, 6.9);']))

# 4. Escape twice.
p = "stop"
SCENES[p] = (6.0, {"key": "esc", "hint_a": "Dos veces seguidas", "hint_b": "Funciona siempre.", "doing": "Ordenando la carpeta Descargas", "n2": "2 de 5", "n3": "3 de 5",
                   "done": "Frenado. No toqué nada más."},
f'''      <div class="layer" style="top: 171px"><div class="key" id="{p}-key" data-var-text="key"></div></div>
      <div class="layer" style="top: 261px; height: 18px">
        <div class="hint" id="{p}-hint-a" data-var-text="hint_a" style="position: absolute"></div>
        <div class="hint" id="{p}-hint-b" data-var-text="hint_b" style="position: absolute; opacity: 0"></div>
      </div>
      <div class="layer" style="bottom: 28px"><div class="pill" id="{p}-pill" style="width: 330px">
        <div class="row" id="{p}-doing">{ARROW}<span data-var-text="doing"></span>
          <span style="position: relative; width: 44px; height: 18px"><span class="small" id="{p}-n2" data-var-text="n2" style="position: absolute; left: 0; top: 0"></span><span class="small" id="{p}-n3" data-var-text="n3" style="position: absolute; left: 0; top: 0; opacity: 0"></span></span></div>
        <div class="row" id="{p}-done" style="opacity: 0">{SQUARE}<span data-var-text="done"></span></div>
      </div></div>''',
"\n".join([swap(f"#{p}-n2", f"#{p}-n3", 1.0),
           press(f"#{p}-key", 2.0, 0.1), press(f"#{p}-key", 2.32, 0.1),
           f'tl.to("#{p}-doing", {{opacity: 0, filter: "blur(4px)", duration: 0.14, ease: "power2.in"}}, 2.44);',
           f'tl.fromTo("#{p}-done", {{opacity: 0, y: 8, filter: "blur(3px)"}}, {{opacity: 1, y: 0, filter: "blur(0px)", duration: 0.4, ease: "power3.out"}}, 2.54);',
           swap(f"#{p}-hint-a", f"#{p}-hint-b", 2.6),
           back(f"#{p}-done", f"#{p}-doing", 5.4), back(f"#{p}-hint-b", f"#{p}-hint-a", 5.4),
           f'tl.set("#{p}-n3", {{opacity: 0}}, 5.4);', f'tl.set("#{p}-n2", {{opacity: 1, y: 0, filter: "blur(0px)"}}, 5.4);']))

ENGLISH = {
    "hold": {"hint_a": "Hold it down", "hint_b": "Let go when you are done", "hint_c": "That is all.", "idle": "Hold ⌥ to talk", "w1": "hi, ", "w2": "can ", "w3": "you ", "w4": "hear me?", "done": "I hear you."},
    "act": {"hint": "Hold it down and say it", "idle": "Say: “open Wikipedia”", "w1": "open ", "w2": "Wikipedia", "done": "Opened Wikipedia · 0.4 s", "tab": "New tab", "site": "en.wikipedia.org", "sub": "The free encyclopedia"},
    "ask": {"to": "To: team@example.com", "send": "Send", "w1": "send ", "w2": "the ", "w3": "email", "question": "Send this?", "about": "The “Send” button of this email", "yes": "Yes", "no": "No",
            "done": "Nothing was sent.", "idle": "Hold ⌥ to talk"},
    "stop": {"hint_a": "Twice in a row", "hint_b": "It always works.", "doing": "Tidying the Downloads folder", "n2": "2 of 5", "n3": "3 of 5", "done": "Stopped. Nothing else was touched."},
}

if __name__ == "__main__":
    start, hosts, english_hosts = 0.0, [], []
    for name, (duration, variables, markup, script) in SCENES.items():
        open(f"compositions/{name}.html", "w").write(scene(name, duration, variables, markup, script))
        hosts.append(f'      <div id="{name}" data-composition-id="{name}" data-composition-src="compositions/{name}.html" data-start="{start}" data-duration="{duration}" '
                     f'data-track-index="1" data-track-kind="graphics" data-width="{W}" data-height="{H}"></div>')
        start += duration
        english_hosts.append((name, duration))
        # The same scene with its words in English: a render of one scene takes its own defaults,
        # so each language is a file (the ids differ so both can be open at once).
        english = scene(f"{name}-en", duration, {**variables, **ENGLISH[name]},
                        markup.replace(f'id="{name}-', f'id="{name}-en-'), script.replace(f"#{name}-", f"#{name}-en-"))
        open(f"compositions/{name}.en.html", "w").write(english)
    for name, duration in english_hosts:              # a scene is rendered alone only when the film mounts it
        hosts.append(f'      <div id="{name}-en" data-composition-id="{name}-en" data-composition-src="compositions/{name}.en.html" data-start="{start}" data-duration="{duration}" '
                     f'data-track-index="1" data-track-kind="graphics" data-width="{W}" data-height="{H}"></div>')
        start += duration
    open("index.html", "w").write(f'''<!doctype html>
<html lang="es">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={W}, height={H}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ margin: 0; width: {W}px; height: {H}px; overflow: hidden; background: #F1F0EE; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{start}" data-width="{W}" data-height="{H}">
{chr(10).join(hosts)}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
''')
    print("wrote", list(SCENES), "total", start, "s")
