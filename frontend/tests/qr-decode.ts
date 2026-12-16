/* Independent test-only raster reader for clean ISO QR byte symbols, ECC M.
 * It reads captured pixels, not the generator input or module matrix. The
 * standard ECC block sizes match the MIT Nayuki reference cited in FE-07.md.
 * No image repair is needed for an uncorrupted browser screenshot. */
import { execFileSync } from "node:child_process";
export function decodeQrScreenshot(png: Buffer, size: number): string {
  const samples = JSON.parse(
    execFileSync(
      process.env.FOOTBY_PYTHON!,
      [
        "-c",
        `from PIL import Image
from io import BytesIO
import sys,json
im=Image.open(BytesIO(sys.stdin.buffer.read())).convert('RGB')
n=int(sys.argv[1]); w,h=im.size
print(json.dumps([[sum(im.getpixel((int((x+4.5)*w/(n+8)),int((y+4.5)*h/(n+8)))))<384 for x in range(n)] for y in range(n)]))`,
        String(size),
      ],
      { input: png, encoding: "utf8" },
    ),
  ) as boolean[][];
  const n = size,
    v = (n - 17) / 4;
  if (!Number.isInteger(v) || v < 1 || v > 20)
    throw Error("Unsupported QR version");
  const formatCoords: number[][] = [];
  for (let i = 0; i < 6; i++) formatCoords.push([8, i]);
  formatCoords.push([8, 7], [8, 8], [7, 8]);
  for (let i = 9; i < 15; i++) formatCoords.push([14 - i, 8]);
  let format = 0;
  formatCoords.forEach(([x, y], i) => {
    if (samples[y][x]) format |= 1 << i;
  });
  const data = (format ^ 0x5412) >> 10;
  if (data >> 3 !== 0) throw Error("Expected QR ECC M");
  const mask = data & 7;
  const fn = Array.from({ length: n }, () => Array<boolean>(n).fill(false));
  const mark = (x: number, y: number) => {
    if (x >= 0 && y >= 0 && x < n && y < n) fn[y][x] = true;
  };
  for (let i = 0; i < n; i++) {
    mark(6, i);
    mark(i, 6);
  }
  for (const [cx, cy] of [
    [3, 3],
    [n - 4, 3],
    [3, n - 4],
  ])
    for (let dy = -4; dy <= 4; dy++)
      for (let dx = -4; dx <= 4; dx++) mark(cx + dx, cy + dy);
  if (v > 1) {
    const count = Math.floor(v / 7) + 2,
      step = Math.floor((v * 8 + count * 3 + 5) / (count * 4 - 4)) * 2;
    const positions = [6];
    for (let p = n - 7; positions.length < count; p -= step)
      positions.splice(1, 0, p);
    for (let i = 0; i < count; i++)
      for (let j = 0; j < count; j++) {
        if (
          (i === 0 && j === 0) ||
          (i === 0 && j === count - 1) ||
          (i === count - 1 && j === 0)
        )
          continue;
        for (let dy = -2; dy <= 2; dy++)
          for (let dx = -2; dx <= 2; dx++)
            mark(positions[i] + dx, positions[j] + dy);
      }
  }
  for (const [x, y] of formatCoords) mark(x, y);
  for (let i = 0; i < 8; i++) mark(n - 1 - i, 8);
  for (let i = 8; i < 15; i++) mark(8, n - 15 + i);
  mark(8, n - 8);
  if (v >= 7)
    for (let i = 0; i < 18; i++) {
      const a = n - 11 + (i % 3),
        b = Math.floor(i / 3);
      mark(a, b);
      mark(b, a);
    }
  const masked = (x: number, y: number) =>
    [
      (x + y) % 2 === 0,
      y % 2 === 0,
      x % 3 === 0,
      (x + y) % 3 === 0,
      (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
      ((x * y) % 2) + ((x * y) % 3) === 0,
      (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
      (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
    ][mask];
  const bits: number[] = [];
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < n; vert++) {
      const y = ((right + 1) & 2) === 0 ? n - 1 - vert : vert;
      for (let j = 0; j < 2; j++) {
        const x = right - j;
        if (!fn[y][x]) bits.push(Number(samples[y][x] !== masked(x, y)));
      }
    }
  }
  let raw = (16 * v + 128) * v + 64;
  if (v >= 2) {
    const count = Math.floor(v / 7) + 2;
    raw -= (25 * count - 10) * count - 55;
    if (v >= 7) raw -= 36;
  }
  const rawBytes = Math.floor(raw / 8);
  const codewords: number[] = [];
  for (let i = 0; i < rawBytes; i++) {
    let b = 0;
    for (let j = 0; j < 8; j++) b = b * 2 + bits[i * 8 + j];
    codewords.push(b);
  }
  const ecc = [
    0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26,
    26, 26,
  ][v];
  const count = [
    0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16,
  ][v];
  const shortLen = Math.floor(rawBytes / count),
    shortCount = count - (rawBytes % count),
    shortData = shortLen - ecc;
  const blocks = Array.from({ length: count }, () => [] as number[]);
  let cursor = 0;
  for (let i = 0; i <= shortLen; i++)
    for (let j = 0; j < count; j++) {
      if (i === shortData && j < shortCount) continue;
      blocks[j].push(codewords[cursor++]);
    }
  const bytes = blocks.flatMap((b, j) =>
    b.slice(0, shortData + (j < shortCount ? 0 : 1)),
  );
  const payload = bytes.flatMap((b) =>
    Array.from({ length: 8 }, (_, i) => (b >> (7 - i)) & 1),
  );
  let offset = 0;
  const read = (length: number) => {
    let b = 0;
    for (let i = 0; i < length; i++) b = b * 2 + payload[offset++];
    return b;
  };
  if (read(4) !== 4) throw Error("Expected byte mode");
  const length = read(v < 10 ? 8 : 16);
  if (length <= 0 || length > bytes.length)
    throw Error("Invalid QR payload length");
  return new TextDecoder("utf-8", { fatal: true }).decode(
    Uint8Array.from({ length }, () => read(8)),
  );
}
