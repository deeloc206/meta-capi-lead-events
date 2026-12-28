// In-browser copy of capi/hashing.py + the score in capi/validator.py, for the "try your own contact" box.
// Pure JS SHA-256 so it also works from file:// where crypto.subtle may be unavailable.
(function (root) {
  const K = new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
  function sha256(str) {
    const bytes = new TextEncoder().encode(str), l = bytes.length, n = ((l + 9 + 63) >> 6) << 6, m = new Uint8Array(n);
    m.set(bytes); m[l] = 0x80;
    const dv = new DataView(m.buffer); dv.setUint32(n - 4, (l * 8) >>> 0); dv.setUint32(n - 8, Math.floor(l / 0x20000000));
    const H = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]), W = new Uint32Array(64);
    const r = (x, y) => (x >>> y) | (x << (32 - y));
    for (let o = 0; o < n; o += 64) {
      for (let i = 0; i < 16; i++) W[i] = dv.getUint32(o + i * 4);
      for (let i = 16; i < 64; i++) { const s0 = r(W[i-15], 7) ^ r(W[i-15], 18) ^ (W[i-15] >>> 3), s1 = r(W[i-2], 17) ^ r(W[i-2], 19) ^ (W[i-2] >>> 10); W[i] = (W[i-16] + s0 + W[i-7] + s1) >>> 0; }
      let [a, b, c, d, e, f, g, h] = H;
      for (let i = 0; i < 64; i++) {
        const t1 = (h + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + W[i]) >>> 0;
        const t2 = ((r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] += a; H[1] += b; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
    }
    return [...H].map(x => x.toString(16).padStart(8, '0')).join('');
  }
  const STATES = { alabama:'al', alaska:'ak', arizona:'az', arkansas:'ar', california:'ca', colorado:'co', connecticut:'ct', delaware:'de', florida:'fl', georgia:'ga', hawaii:'hi', idaho:'id', illinois:'il', indiana:'in', iowa:'ia', kansas:'ks', kentucky:'ky', louisiana:'la', maine:'me', maryland:'md', massachusetts:'ma', michigan:'mi', minnesota:'mn', mississippi:'ms', missouri:'mo', montana:'mt', nebraska:'ne', nevada:'nv', 'new hampshire':'nh', 'new jersey':'nj', 'new mexico':'nm', 'new york':'ny', 'north carolina':'nc', 'north dakota':'nd', ohio:'oh', oklahoma:'ok', oregon:'or', pennsylvania:'pa', 'rhode island':'ri', 'south carolina':'sc', 'south dakota':'sd', tennessee:'tn', texas:'tx', utah:'ut', vermont:'vt', virginia:'va', washington:'wa', 'west virginia':'wv', wisconsin:'wi', wyoming:'wy', 'district of columbia':'dc' };
  const letters = v => (v || '').trim().toLowerCase().normalize('NFC').replace(/[^\p{L}]/gu, '');
  const N = {
    em: v => { v = (v || '').trim().toLowerCase(); return /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(v) ? v : null; },
    ph: v => { if (!v) return null; let d = v.replace(/\D/g, ''); const t = v.trim(); if (t.startsWith('00')) d = d.slice(2); if (!t.startsWith('+') && !t.startsWith('00') && d.length === 10) d = '1' + d; return d.length >= 8 && d.length <= 15 ? d : null; },
    fn: v => letters(v) || null, ln: v => letters(v) || null, ct: v => letters(v) || null,
    st: v => { const s = (v || '').trim().toLowerCase(); return s.length === 2 && /^[a-z]+$/.test(s) ? s : STATES[s] || null; },
    zp: v => { const z = (v || '').trim().toLowerCase().replace(/[\s-]/g, ''); const m = z.match(/^(\d{5})/); return m ? m[1] : null; },
    country: v => { const s = (v || '').trim().toLowerCase(); return s.length === 2 ? s : ({ 'united states': 'us', usa: 'us' })[s] || null; },
  };
  const WEIGHTS = [[['em'], 3.0, 'email'], [['ph'], 2.5, 'phone'], [['fbc'], 1.5, 'click ID (fbc)'], [['external_id'], 1.0, 'external_id'],
    [['client_ip_address', 'client_user_agent'], 0.75, 'IP + user agent'], [['fbp'], 0.5, 'browser ID (fbp)'], [['fn', 'ln'], 0.5, 'first + last name'], [['ct', 'st', 'zp'], 0.25, 'city, state, zip']];
  function score(ud) {
    let total = 0; const have = [], missing = [];
    for (const [keys, w, label] of WEIGHTS) { if (keys.every(k => ud[k] && (!Array.isArray(ud[k]) || ud[k].length))) { total += w; have.push(label); } else missing.push({ key: label, adds: w }); }
    total = Math.round(total * 100) / 100;
    missing.sort((a, b) => b.adds - a.adds);
    return { score: total, grade: total >= 8 ? 'Great' : total >= 6 ? 'Good' : total >= 4 ? 'OK' : 'Poor', have, missing };
  }
  // Port of capi/validator.py validate(): same checks, same messages (a page test compares them with the Python run).
  const HASHED = ['em', 'ph', 'fn', 'ln', 'ct', 'st', 'zp', 'country', 'external_id'];
  const SOURCES = ['website', 'system_generated', 'phone_call', 'email', 'chat', 'physical_store', 'app', 'business_messaging', 'other'];
  const STD = ['Lead', 'Schedule', 'Purchase', 'CompleteRegistration', 'Contact', 'SubmitApplication'];
  const repr = v => v == null ? 'None' : typeof v === 'string' ? `'${v}'` : String(v);
  function validate(ev, nowUnix, { standardEvents = STD } = {}) {
    const errors = [], warnings = [];
    if (!standardEvents.includes(ev.event_name)) errors.push(`event_name ${repr(ev.event_name)} is not a standard event in this mapping`);
    const t = ev.event_time;
    if (!Number.isInteger(t)) errors.push('event_time must be a unix timestamp in seconds');
    else {
      if (nowUnix - t > 7 * 24 * 3600) errors.push(`event_time is ${Math.floor((nowUnix - t) / 86400)} days old; Meta rejects events older than 7 days`);
      if (t - nowUnix > 60) errors.push('event_time is in the future');
    }
    if (!ev.event_id) warnings.push('no event_id: browser and server copies of this event cannot be deduplicated');
    const src = ev.action_source;
    if (!SOURCES.includes(src)) errors.push(`action_source ${repr(src)} is not valid`);
    if (src === 'website') {
      if (!ev.event_source_url) errors.push('website events need event_source_url');
      if (!(ev.user_data || {}).client_user_agent) errors.push('website events need client_user_agent');
    }
    const cd = ev.custom_data || {};
    if (ev.event_name === 'Purchase') {
      if (cd.value == null) errors.push('Purchase requires custom_data.value');
      if (!cd.currency) errors.push('Purchase requires custom_data.currency');
      else if (!/^[A-Z]{3}$/.test(cd.currency)) errors.push(`currency ${repr(cd.currency)} is not a 3-letter ISO 4217 code`);
    }
    const ud = ev.user_data || {};
    for (const k of HASHED) for (const v of ud[k] || []) if (!/^[0-9a-f]{64}$/.test(v || '')) errors.push(`user_data.${k} is not a SHA-256 hash (raw PII must never be sent)`);
    if (!['em', 'ph', 'external_id', 'fbc', 'fbp', 'client_ip_address'].some(k => ud[k] && (!Array.isArray(ud[k]) || ud[k].length))) errors.push('no customer information parameters: Meta cannot match this event');
    const s = score(ud);
    if (s.score < 4) warnings.push(`weak match keys: ${s.grade} (${s.score}/10): has ${s.have.join(', ') || 'nothing'}.${s.missing.length ? ` Biggest gain: add ${s.missing[0].key} (+${s.missing[0].adds}).` : ''}`);
    return { ok: !errors.length, errors, warnings, match: s };
  }
  N.external_id = v => (v == null || String(v).trim() === '') ? null : String(v).trim();
  root.CAPI = { sha256, N, score, validate };
})(typeof window !== 'undefined' ? window : globalThis);
