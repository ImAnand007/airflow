const STAMP_SEEDS = [7, 19, 31, 43];

/** The filters that make flat shapes look inked, and the paper grain over the whole page. */
export function Ink() {
  return (
    <>
      <svg width="0" height="0" className="ink-defs" aria-hidden="true">
        <filter id="ink" x="-6%" y="-6%" width="112%" height="112%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.025 0.0325" numOctaves="2" seed="3" result="n" />
          <feDisplacementMap in="SourceGraphic" in2="n" scale="1.9" xChannelSelector="R" yChannelSelector="G" />
        </filter>
        {STAMP_SEEDS.map((seed, index) => (
          <filter key={seed} id={`stamp-${index + 1}`} x="-12%" y="-25%" width="124%" height="150%" colorInterpolationFilters="sRGB">
            <feTurbulence type="fractalNoise" baseFrequency="0.055 0.085" numOctaves="2" seed={seed} result="n" />
            <feDisplacementMap in="SourceGraphic" in2="n" scale="3.4" xChannelSelector="R" yChannelSelector="G" />
          </filter>
        ))}
        <linearGradient id="cloud-fill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" className="cloud-a" />
          <stop offset="0.55" className="cloud-b" />
          <stop offset="1" className="cloud-c" />
        </linearGradient>
      </svg>
      <div className="grain" aria-hidden="true" />
      <svg className="contours" viewBox="0 0 900 700" aria-hidden="true" preserveAspectRatio="xMaxYMin slice">
        {Array.from({ length: 11 }, (_, ring) => (
          <path
            key={ring}
            d={`M ${420 + ring * 34} -40 C ${300 + ring * 30} ${140 + ring * 18}, ${520 + ring * 26} ${300 + ring * 30}, ${940} ${360 + ring * 44}`}
          />
        ))}
      </svg>
    </>
  );
}
