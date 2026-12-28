// Minimal fragmented-MP4 muxer for one H.264 video track (WebCodecs "avc" output).
// initSegment(): ftyp+moov. fragment(): moof+mdat holding exactly one sample.
(function () {
  const te = new TextEncoder();

  function u32(n) { return [(n >>> 24) & 255, (n >>> 16) & 255, (n >>> 8) & 255, n & 255]; }
  function u16(n) { return [(n >>> 8) & 255, n & 255]; }
  function u64(n) { const hi = Math.floor(n / 4294967296); return [...u32(hi), ...u32(n >>> 0)]; }
  function zeros(n) { return new Array(n).fill(0); }

  function concat(parts) {
    const arrs = parts.map(p => (p instanceof Uint8Array ? p : Uint8Array.from(p)));
    const out = new Uint8Array(arrs.reduce((s, a) => s + a.length, 0));
    let o = 0;
    for (const a of arrs) { out.set(a, o); o += a.length; }
    return out;
  }

  function box(type, ...parts) {
    const body = concat(parts);
    return concat([u32(body.length + 8), te.encode(type), body]);
  }
  function fullbox(type, version, flags, ...parts) {
    return box(type, [version, (flags >>> 16) & 255, (flags >>> 8) & 255, flags & 255], ...parts);
  }

  const MATRIX = [...u32(0x10000), ...u32(0), ...u32(0), ...u32(0), ...u32(0x10000), ...u32(0), ...u32(0), ...u32(0), ...u32(0x40000000)];

  function initSegment({ width, height, timescale, avcC }) {
    const ftyp = box("ftyp", te.encode("iso5"), u32(512), te.encode("iso5"), te.encode("iso6"), te.encode("mp41"));
    const mvhd = fullbox("mvhd", 0, 0, u32(0), u32(0), u32(timescale), u32(0), u32(0x10000), u16(0x100), zeros(10), MATRIX, zeros(24), u32(2));
    const tkhd = fullbox("tkhd", 0, 3, u32(0), u32(0), u32(1), u32(0), u32(0), zeros(8), u16(0), u16(0), u16(0), u16(0), MATRIX, u32(width << 16), u32(height << 16));
    const mdhd = fullbox("mdhd", 0, 0, u32(0), u32(0), u32(timescale), u32(0), u16(0x55c4), u16(0));
    const hdlr = fullbox("hdlr", 0, 0, u32(0), te.encode("vide"), zeros(12), te.encode("VideoHandler\0"));
    const vmhd = fullbox("vmhd", 0, 1, zeros(8));
    const dinf = box("dinf", fullbox("dref", 0, 0, u32(1), fullbox("url ", 0, 1)));
    const avc1 = box("avc1",
      zeros(6), u16(1), zeros(16), u16(width), u16(height),
      u32(0x480000), u32(0x480000), u32(0), u16(1), zeros(32), u16(0x18), u16(0xffff),
      box("avcC", new Uint8Array(avcC)));
    const stbl = box("stbl",
      fullbox("stsd", 0, 0, u32(1), avc1),
      fullbox("stts", 0, 0, u32(0)),
      fullbox("stsc", 0, 0, u32(0)),
      fullbox("stsz", 0, 0, u32(0), u32(0)),
      fullbox("stco", 0, 0, u32(0)));
    const minf = box("minf", vmhd, dinf, stbl);
    const trak = box("trak", tkhd, box("mdia", mdhd, hdlr, minf));
    const mvex = box("mvex", fullbox("trex", 0, 0, u32(1), u32(1), u32(0), u32(0), u32(0)));
    return concat([ftyp, box("moov", mvhd, trak, mvex)]);
  }

  function fragment({ seq, baseTime, duration, data, keyframe }) {
    const flags = keyframe ? 0x02000000 : 0x01010000;
    const build = (dataOffset) => box("moof",
      fullbox("mfhd", 0, 0, u32(seq)),
      box("traf",
        fullbox("tfhd", 0, 0x020000, u32(1)),
        fullbox("tfdt", 1, 0, u64(baseTime)),
        fullbox("trun", 0, 0x000701, u32(1), u32(dataOffset), u32(duration), u32(data.byteLength), u32(flags))));
    const size = build(0).length;
    const moof = build(size + 8);
    return concat([moof, box("mdat", new Uint8Array(data))]);
  }

  window.FMP4 = { initSegment, fragment };
})();
