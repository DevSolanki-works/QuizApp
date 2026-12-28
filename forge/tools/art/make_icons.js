/**
 * Builds frontend/app/icons.js from Phosphor Icons (MIT).
 *
 *   npm install --no-save @phosphor-icons/core
 *   node forge/tools/art/make_icons.js [folder that holds node_modules]
 *
 * UI icons become <symbol id="i-NAME">, used as
 *   <svg class="ico"><use href="#i-NAME"/></svg>
 * Cover icons are the pictures art.js can put on a typed topic's cover.
 */
const fs = require('fs');
const path = require('path');

const root = process.argv[2] || process.cwd();
const assets = path.join(root, 'node_modules/@phosphor-icons/core/assets');

// name in the app: [Phosphor name, weight]
const UI = {
  coin: ['coin'], trophy: ['trophy'], ticket: ['ticket'], duel: ['sword'], team: ['users-three'],
  host: ['house'], join: ['key'], daily: ['calendar-check'], gift: ['gift'],
  ranks: ['ranking', 'regular'], shop: ['storefront', 'regular'], home: ['house', 'regular'],
  user: ['user', 'regular'], gear: ['gear-six', 'regular'],
  'ranks-on': ['ranking'], 'shop-on': ['storefront'], 'home-on': ['house'], 'user-on': ['user'], 'gear-on': ['gear-six'],
  back: ['arrow-left', 'bold'], search: ['magnifying-glass', 'bold'], close: ['x', 'bold'],
  next: ['caret-right', 'bold'], check: ['check', 'bold'], refresh: ['arrow-clockwise', 'bold'],
  fire: ['fire'], half: ['circle-half'], freeze: ['snowflake'], double: ['number-square-two'], clock: ['clock'],
  share: ['share-network'], copy: ['copy'], done: ['check-circle'], video: ['video'], target: ['target'],
  games: ['game-controller'], volume: ['speaker-high'], bell: ['bell'], music: ['music-notes'], trash: ['trash'],
  lock: ['lock-simple'], unlock: ['lock-simple-open'], warning: ['warning-circle'], info: ['info'],
  help: ['question'], download: ['download-simple'], globe: ['globe-hemisphere-east'], heart: ['heart'],
  shield: ['shield-check'], shuffle: ['shuffle', 'bold'], lightning: ['lightning'], pencil: ['pencil-simple'],
  star: ['star'], leave: ['sign-out', 'bold'], mail: ['envelope-simple'], file: ['file-text'], 'add-friend': ['user-plus'],
};

const COVER = [
  'airplane', 'anchor', 'atom', 'balloon', 'bank', 'barbell', 'baseball', 'basketball', 'bicycle', 'bird', 'boat', 'bone',
  'book-open', 'brain', 'bug', 'buildings', 'butterfly', 'cake', 'calculator', 'camera', 'car-profile', 'castle-turret',
  'cat', 'cloud-sun', 'code', 'coffee', 'cooking-pot', 'cow', 'crown', 'currency-dollar', 'dog', 'dress', 'film-slate',
  'fish', 'flag', 'flag-checkered', 'flask', 'flower-lotus', 'football', 'game-controller', 'gavel', 'ghost', 'globe-hemisphere-east', 'guitar', 'hamburger',
  'heart', 'heartbeat', 'horse', 'ice-cream', 'leaf', 'lightning', 'mask-happy', 'math-operations', 'microphone-stage', 'motorcycle',
  'mountains', 'music-notes', 'orange', 'paint-brush', 'paw-print', 'person-simple-run', 'piano-keys', 'pill', 'pizza', 'plant', 'planet',
  'police-car', 'robot', 'rocket-launch', 'scroll', 'shield', 'shirt-folded', 'skull', 'sneaker', 'soccer-ball', 'stethoscope', 'sun', 'swimming-pool',
  'sword', 'television-simple', 'tennis-ball', 'train', 'translate', 'tree', 'tree-palm', 'umbrella', 'volleyball', 'watch', 'waves', 'wine',
];

function inner(name, weight = 'fill') {
  const file = path.join(assets, weight, `${name}${weight === 'regular' ? '' : `-${weight}`}.svg`);
  return fs.readFileSync(file, 'utf8').replace(/^<svg[^>]*>|<\/svg>\s*$/g, '');
}

const symbols = Object.entries(UI)
  .map(([id, [name, weight]]) => `<symbol id="i-${id}" viewBox="0 0 256 256">${inner(name, weight)}</symbol>`);
const cover = Object.fromEntries(COVER.map((name) => [name, inner(name)]));

fs.writeFileSync(path.join(__dirname, '../../frontend/app/icons.js'), `/* Made by tools/art/make_icons.js from Phosphor Icons (MIT, vendor/LICENSE-phosphor-icons.txt). Don't edit by hand. */
document.body.insertAdjacentHTML('afterbegin', '<svg width="0" height="0" style="position:absolute" aria-hidden="true">'
${symbols.map((s) => `  + '${s}'`).join('\n')}
  + '</svg>');

const COVER_ICONS = {
${Object.entries(cover).map(([k, v]) => `  '${k}': '${v}',`).join('\n')}
};
`);
