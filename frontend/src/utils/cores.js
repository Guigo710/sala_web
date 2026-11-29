/** Cálculos de cor para garantir contraste AA (WCAG 2.1) em fundos gerados a partir da cor do tipo. */

const paraRgb = (hex) => {
  const h = hex.replace('#', '');
  const cheio = h.length === 3 ? [...h].map((c) => c + c).join('') : h;
  return [0, 2, 4].map((i) => parseInt(cheio.slice(i, i + 2), 16));
};
const paraHex = (rgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;

/** Mistura `cor` com branco: `proporcao` = quanto da cor fica (0 a 1). */
export const clarear = (cor, proporcao) => paraHex(paraRgb(cor).map((v) => v * proporcao + 255 * (1 - proporcao)));

const luminancia = (hex) => {
  const [r, g, b] = paraRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

/** Razão de contraste entre duas cores (1 a 21). AA texto normal: ≥ 4,5. */
export function contraste(a, b) {
  const [l1, l2] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}
