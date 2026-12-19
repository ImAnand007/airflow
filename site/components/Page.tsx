import { Bench } from "@/components/Bench";
import { Corner } from "@/components/Corner";
import { Ink } from "@/components/Ink";
import { Lockup } from "@/components/Lockup";
import { Prompt } from "@/components/Prompt";
import { Works } from "@/components/Works";
import { COPY, type Lang } from "@/lib/copy";
import { DOWNLOAD_URL, REPO_URL } from "@/lib/links";

const CLIPS = ["hold", "act", "ask", "stop"];

export function Page({ lang }: { lang: Lang }) {
  const copy = COPY[lang];
  return (
    <div className="sheet">
      <Ink />
      <div className="sky" data-part="clouds" aria-hidden="true" />
      <Corner copy={copy} lang={lang} />
      <main className="page">
        <header className="hero">
          <h1 className="hero-mark" data-part="logo">
            <Lockup />
          </h1>
          <p className="lead" data-part="lead">
            {copy.lead.map((part, index) =>
              typeof part === "string" ? part : <strong className="stamp" key={index}>{part[0]}</strong>,
            )}
          </p>
          <p className="second">
            {copy.second.map((say, index) => (
              <span key={say}>
                <code>“{say}”</code>
                {index < copy.second.length - 1 ? ", " : ""}
              </span>
            ))}
            {copy.secondTail}
          </p>
          <div className="actions" data-part="download">
            <a className="download" href={DOWNLOAD_URL}>
              {copy.download} <span aria-hidden="true">↓</span>
            </a>
            {copy.soon.map((name) => (
              <span key={name} className="redacted" style={{ width: `${name.length + 1}ch` }} title={name} aria-hidden="true" />
            ))}
            <a className="plain" href={REPO_URL}>
              {copy.github} <span aria-hidden="true">↗</span>
            </a>
          </div>
          <div className="notes" data-part="notes" />
          <div className="prompt-row">
            <Prompt copy={copy} lang={lang} />
            <a className="plain dim" href="#clips">
              {copy.clipsLink} <span aria-hidden="true">↓</span>
            </a>
          </div>
          <p className="requires">{copy.requires}</p>
        </header>

        <section className="band" id="benchmarks" data-part="benchmarks" aria-labelledby="benchmarks-title">
          <div className="rail">
            <h2 id="benchmarks-title">{copy.bench.title}</h2>
            <p>{copy.bench.about}</p>
          </div>
          <Bench copy={copy} />
        </section>

        <section className="band" id="how" data-part="how" aria-labelledby="how-title">
          <div className="rail">
            <h2 id="how-title">{copy.works.title}</h2>
            <p>{copy.works.about}</p>
          </div>
          <Works copy={copy} lang={lang} />
        </section>

        <section className="band" id="clips" data-part="clips" aria-labelledby="clips-title">
          <div className="rail">
            <h2 id="clips-title">{copy.clips.title}</h2>
            <p>{copy.clips.about}</p>
          </div>
          <div className="clips">
            {CLIPS.map((name, index) => (
              <figure key={name}>
                <video autoPlay muted loop playsInline preload="metadata" poster={`/video/${name}.webp`} width={520} height={514}>
                  <source src={`/video/${name}.${lang}.mp4`} type="video/mp4" />
                </video>
                <figcaption>
                  <span className="dim">0{index + 1}</span> {copy.clips.names[index]}
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      </main>
      <footer className="foot" data-part="footer">
        <Lockup small />
        <p>
          ©2026 freefall · {copy.foot} · <a href={REPO_URL}>{copy.github}</a>
        </p>
      </footer>
    </div>
  );
}
