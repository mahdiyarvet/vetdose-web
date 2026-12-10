/* Line-art animal icons that replace the emoji. Same look as Tabler Icons (24x24 grid, round 1.8px stroke,
 * colour = currentColor), so they follow the theme. No network, no font: inline SVG.
 * speciesIcon(emoji) takes the emoji that the server sends for a species and returns an HTML string. */
(function () {
  const svg = (body) =>
    `<svg class="sp-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ` +
    `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
  const dot = (x, y, r = 0.7) => `<circle cx="${x}" cy="${y}" r="${r}" fill="currentColor" stroke="none"/>`;

  const ICONS = {
    rabbit: svg(
      '<path d="M9.4 11.2C8 8.6 7.7 5.4 8.3 3.6c.5-1.3 1.9-1.2 2.3.2.4 1.5.5 3.4.4 5.2"/>' +
      '<path d="M14.6 11.2c1.4-2.6 1.7-5.8 1.1-7.6-.5-1.3-1.9-1.2-2.3.2-.4 1.5-.5 3.4-.4 5.2"/>' +
      '<path d="M6.3 16.2c0-3 2.5-5.2 5.7-5.2s5.7 2.2 5.7 5.2c0 2.8-2.4 4.8-5.7 4.8s-5.7-2-5.7-4.8z"/>' +
      dot(9.6, 15.4) + dot(14.4, 15.4) + '<path d="M11 17.7h2"/>'),
    rodent: svg(
      '<path d="M4.5 16c0-3.6 3-6.6 7-6.6 1.3 0 2.4.3 3.4.8L19 9.6c.9.4 1.3 1.4 1 2.3-.3.9-1.3 1.5-2.4 1.6.1 1 0 1.8-.3 2.5H8.5C6 16 4.5 16 4.5 16z"/>' +
      '<circle cx="14.2" cy="7" r="2.1"/>' + dot(17.5, 11.2, 0.6) +
      '<path d="M4.7 14.6c-1.6-.4-2.7-1.5-2.7-3.1"/><path d="M8 16v2M13.5 16v2"/>'),
    bird: svg(
      '<g transform="translate(12.7 12.6) scale(1.12) translate(-12.7 -12.6)">' +
      '<circle cx="14" cy="7" r="3.5"/><path d="M10.7 7.6c-1.8.2-2.6 1.4-2.1 3 1-.1 2-.7 2.6-1.6"/>' +
      dot(14.6, 6.5) +
      '<path d="M16.8 9.6c1.4 2.7 1 6.2-.9 9.2L14.6 21"/><path d="M12.1 10.4c-1.3 2.6-1.2 6.4 1 10.6"/>' +
      '<path d="M13.2 21.4l-.9 1.3M15 21.6l1 1.2"/></g>'),
    lizard: svg(
      '<g transform="translate(12 11.5) scale(1.12) translate(-12 -11.5)">' +
      '<path d="M12 3c1.7 0 2.5 1.2 2.5 2.7 0 1.4-.8 2.3-1.2 3.4-.3 1-.3 2.3-.2 3.4.2 2.7 1.4 4.2 3.2 5 1.4.7 2.3 1.6 2.3 3.1"/>' +
      '<path d="M12 3c-1.7 0-2.5 1.2-2.5 2.7 0 1.4.8 2.3 1.2 3.4.3 1 .3 2.3.1 3.4-.2 1.6-.8 2.7-1.7 3.5"/>' +
      '<path d="M13.3 10.2l3.4-1.9 1.3.6M10.7 10.2L7.4 8.3l-1.3.6M13.2 14.8l3.4 1.2.7 1.3M10.9 14.8L7.5 16l-.7 1.3"/>' +
      dot(11.2, 5.2, 0.55) + dot(12.8, 5.2, 0.55) + '</g>'),
    snake: svg(
      '<path d="M5.5 20c-2 0-3-1.3-3-2.8 0-1.8 1.7-2.7 4-2.7h6c2.1 0 3.5-1.1 3.5-2.8s-1.4-2.7-3.4-2.7H9c-1.8 0-3-1-3-2.5S7.2 3.5 9 3.5h7.2"/>' +
      '<path d="M16.2 3.5l1.8-.9v1.8L16.2 3.5z"/><path d="M18.2 3.5h2.3M20.5 3.5l.9-.8M20.5 3.5l.9.8"/>'),
    turtle: svg(
      '<path d="M4 15.2C4 10.8 7.6 7.4 12 7.4s8 3.4 8 7.8H4z"/>' +
      '<path d="M9.3 8.2l1.2 7M14.7 8.2l-1.2 7M6.2 12h11.6"/>' +
      '<path d="M7 15.2v2.4h2.4v-2.4M14.6 15.2v2.4H17v-2.4"/><path d="M20 11.6c1.3-.1 2.2.5 2.2 1.5s-.9 1.6-2.2 1.5"/>' +
      '<path d="M4 14.2l-1.6.9"/>' + dot(21, 12.6, 0.5)),
    frog: svg(
      '<circle cx="8" cy="7" r="2.6"/><circle cx="16" cy="7" r="2.6"/>' + dot(8, 7, 0.8) + dot(16, 7, 0.8) +
      '<path d="M4.5 16.8c0-3.5 3-6.2 7.5-6.2s7.5 2.7 7.5 6.2c0 1.8-1.4 3.1-3.2 3.1H7.7c-1.8 0-3.2-1.3-3.2-3.1z"/>' +
      '<path d="M8.4 15.6c2 1.4 5.2 1.4 7.2 0"/>'),
    cow: svg(
      '<path d="M7.2 8.4c0-1.9 1.5-3.3 4.8-3.3s4.8 1.4 4.8 3.3v6.8c0 2.8-1.4 4-4.8 4s-4.8-1.2-4.8-4z"/>' +
      '<path d="M7.6 7C6 7 4.8 6 4.2 4.4M16.4 7c1.6 0 2.8-1 3.4-2.6"/>' +
      '<path d="M7.2 9.8L3.4 9.3l.5 2.3 3.3.9M16.8 9.8l3.8-.5-.5 2.3-3.3.9"/>' +
      '<path d="M8.7 14.8h6.6v2.2c0 1-1.2 1.7-3.3 1.7s-3.3-.7-3.3-1.7z"/>' + dot(10.4, 16.5, 0.55) + dot(13.6, 16.5, 0.55) +
      dot(9.6, 10.6) + dot(14.4, 10.6)),
    fish: '<i class="ti ti-fish" aria-hidden="true"></i>',
    dog: '<i class="ti ti-dog" aria-hidden="true"></i>',
    cat: '<i class="ti ti-cat" aria-hidden="true"></i>',
    horse: '<i class="ti ti-horse" aria-hidden="true"></i>',
    pig: '<i class="ti ti-pig" aria-hidden="true"></i>',
    paw: '<i class="ti ti-paw" aria-hidden="true"></i>'
  };

  // emoji sent by the server -> icon name (anything not listed falls back to a paw)
  const MAP = {
    "🐕": "dog", "🐶": "dog", "🐈": "cat", "🐱": "cat", "🐎": "horse", "🐄": "cow", "🐮": "cow",
    "🐖": "pig", "🐷": "pig", "🐇": "rabbit", "🐰": "rabbit",
    "🐹": "rodent", "🐭": "rodent", "🐁": "rodent", "🐀": "rodent", "🐿": "rodent",
    "🦜": "bird", "🐦": "bird", "🐤": "bird", "🐔": "bird", "🕊": "bird", "🦆": "bird", "🦅": "bird", "🦢": "bird",
    "🦎": "lizard", "🐍": "snake", "🐢": "turtle", "🐸": "frog",
    "🐟": "fish", "🐠": "fish", "🦈": "fish", "🎏": "fish",
    "🐑": "sheep", "🐐": "goat", "🦦": "ferret",
    "🐒": "primate", "🦘": "marsupial", "🦔": "hedgehog"
  };

  window.speciesIconName = function (emoji) {
    const first = Array.from(String(emoji || ""))[0] || "";
    return MAP[first] || "paw";
  };

  // The species' own name picks its photo first, so two different animals never share one picture
  // (a sugar glider is not a guinea pig); the emoji is only the fallback. Checked in order: first match wins.
  const BY_NAME = [
    [/sugar glider/, "sugarglider"], [/hedgehog/, "hedgehog"], [/chinchilla/, "chinchilla"],
    [/hamster/, "hamster"], [/gerbil/, "gerbil"], [/degu/, "degu"], [/prairie dog/, "prairiedog"],
    [/guinea pig/, "rodent"], [/^rats?$/, "rat"], [/^mice$|^mouse$/, "mouse"], [/rodent|small mammal/, "rodent"],
    [/marsupial|wallab|kangaroo/, "marsupial"], [/lemur|prosimian/, "lemur"], [/marmoset/, "marmoset"],
    [/primate|monkey|macaque/, "primate"], [/ferret/, "ferret"], [/rabbit/, "rabbit"],
    [/pigeon|dove/, "pigeon"], [/raptor|kestrel|hawk|eagle|buzzard|falcon|\bowls?\b/, "raptor"],
    [/chicken|poultry|hen/, "chicken"], [/duck|waterfowl|goose|swan/, "duck"],
    [/cockatiel|parakeet|budgerigar|small psittacid/, "budgie"],
    [/passerine|finch|canar|thrush|ornamental bird/, "finch"],
    [/bearded dragon/, "beardeddragon"], [/chameleon/, "chameleon"], [/gecko/, "gecko"],
    [/tortoise|box turtle/, "tortoise"], [/koi/, "koi"], [/shark/, "shark"]
  ];
  window.speciesIconFor = function (species) {
    const name = String(species?.key || species?.label_en || "").toLowerCase();
    // a species whose own photo is not here yet keeps the photo of its emoji (never a blank paw)
    for (const [re, icon] of BY_NAME) if (re.test(name) && PHOTOS.has(icon)) return icon;
    return window.speciesIconName(species?.emoji);
  };

  // Real photos (static/animals/*.webp, CC0/public domain, see static/animals/credits.json). The picture itself
  // comes from style.css, so the service worker stores it with the stylesheet. Without a photo: the line-art icon.
  const PHOTOS = new Set(["dog", "cat", "horse", "cow", "pig", "sheep", "goat", "rabbit", "rodent", "ferret",
                          "bird", "lizard", "snake", "turtle", "frog", "fish",
                          "sugarglider", "hedgehog", "chinchilla", "hamster",
                          "rat", "gerbil", "primate", "marmoset", "marsupial", "prairiedog", "pigeon", "chicken", "duck", "finch", "budgie", "beardeddragon",
                          "chameleon", "gecko", "tortoise", "koi", "shark", "lemur", "mouse", "raptor"]);
  const icon = (name) => PHOTOS.has(name)
    ? `<span class="sp-icon sp-photo" data-icon="${name}"></span>`
    : `<span class="sp-icon" data-icon="${name}">${ICONS[name] || ICONS.paw}</span>`;
  window.speciesIcon = function (species) {
    return icon(typeof species === "string" ? window.speciesIconName(species) : window.speciesIconFor(species));
  };
  window.speciesIconByName = function (name) { return icon(name); };
})();
