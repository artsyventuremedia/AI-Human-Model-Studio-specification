export const GARMENT_CATEGORIES = ["top", "bottom", "dress", "outerwear", "ethnic", "saree", "kurta", "suit", "jewellery", "accessory", "footwear", "bag", "eyewear"];

/** Marketplace output formats (client-side export crop/resize of generated catalogue images). */
export const MARKETPLACE_FORMATS = [
  { id: "square", label: "Square 1:1 · 2000×2000 (Amazon / Shopify)", width: 2000, height: 2000, aspect: 1 },
  { id: "3x4", label: "Portrait 3:4 · 1500×2000 (Myntra / Zalando)", width: 1500, height: 2000, aspect: 3 / 4 },
  { id: "4x5", label: "Portrait 4:5 · 1600×2000 (Instagram shop)", width: 1600, height: 2000, aspect: 4 / 5 },
  { id: "2x3", label: "Portrait 2:3 · 1334×2000 (lookbook)", width: 1334, height: 2000, aspect: 2 / 3 },
];
