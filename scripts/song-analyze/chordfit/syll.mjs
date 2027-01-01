export const VOW = /[аеєиіїоуюяёaeiouy]/i, LET = /[\p{L}\p{N}'’ʼ]/u;

// Початки складів у слові (номери літер): склад — голосна з приголосними перед нею. Між голосними одна приголосна — до наступного складу;
// кілька — склад відкритий (жи-ття, бла-го-сло-вив), крім сонорного перед іншою (сер-цем, кін-ця); й, ь, апостроф — з попереднім.
export function syllables(w) {
  const v = []; for (let i = 0; i < w.length; i++) if (VOW.test(w[i])) v.push(i);
  if (!v.length) return [0];
  const st = [0];
  for (let k = 1; k < v.length; k++) {
    const a = v[k - 1] + 1, b = v[k];
    const cons = []; for (let i = a; i < b; i++) if (LET.test(w[i])) cons.push(i);
    let cut;
    if (!cons.length) cut = b;
    else if (cons.length === 1) cut = cons[0];
    else { let j = 0; while (j < cons.length - 1 && /[йь'’ʼ]/i.test(w[cons[j + 1]] || '')) j++; cut = /[йь'’ʼ]/i.test(w[cons[j]]) ? (cons[j + 1] ?? b) : /[рлмнвй]/i.test(w[cons[0]]) && cons.length > 1 ? cons[1] : cons[0]; }
    st.push(cut);
  }
  return st;
}

// Склад, на якому стоїть акорд: останній початок складу ≤ at
export const sylOf = (w, at) => { let s = 0; w.syl.forEach((x, i) => { if (x <= at) s = i; }); return s; };

// або всередині збігу приголосних після голосної (під|несу, від|чув) — межа складу там неоднозначна, лишаємо як поставила людина.
export function snapStart(text, at) {
  if (!at) return null;
  const syl = syllables(text), st = syl[sylOf({ syl }, at)];
  if (st === at) return null;
  const isC = ch => ch && LET.test(ch) && !VOW.test(ch);
  if (isC(text[at - 1]) && isC(text[at]) && [...text.slice(0, at)].some(x => VOW.test(x))) return null;
  return st;
}
