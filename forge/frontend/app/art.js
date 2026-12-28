/**
 * art.js — topic covers and block characters, drawn in code.
 *
 * Covers: the ten Quick Picks have their own drawing. Every other topic gets a
 * cover made from its name, so the same topic always looks the same, with
 * nothing to download and no cost.
 *
 * Characters: each player is a coloured block with a face, picked from their
 * name, so a player looks the same on every screen.
 */

const Art = (() => {
  /* ── COVERS (150 x 206 units) ───────────────────────────── */

  const paper = (color) => `<rect width="150" height="206" fill="${color}"/>`;
  const text = (x, y, font, size, color, words) =>
    `<text x="${x}" y="${y}" text-anchor="middle" font-family="'Cover ${font}', var(--font), sans-serif" font-size="${size}" fill="${color}">${words}</text>`;

  const DRAWN = {
    'Space & Astronomy': () => paper('#13235b')+`<circle cx="75" cy="206" r="150" fill="#1b3180"/><circle cx="75" cy="206" r="112" fill="#2643a6"/><g transform="rotate(-20 75 122)"><ellipse cx="75" cy="122" rx="68" ry="17" fill="none" stroke="#ffd9a0" stroke-width="7"/><circle cx="75" cy="122" r="39" fill="#f58a3c"/><path d="M37 113h76M36 126h78M42 139h66" stroke="#d9601c" stroke-width="6"/><path d="M7 122a68 17 0 0 0 136 0" fill="none" stroke="#ffd9a0" stroke-width="7"/></g>`+text(75, 48, 'Monoton',30,'#ffd9a0','SPACE'),
    'Football': () => paper('#1f8a4c')+`<path d="M0 0h150v34H0zM0 68h150v34H0zM0 136h150v34H0z" fill="#27a05a"/><circle cx="75" cy="206" r="52" fill="none" stroke="#fff" stroke-width="4"/>`+text(75, 44, 'Bungee',25,'#fff','FOOT')+text(75, 69, 'Bungee',25,'#fff','BALL')+`<g transform="translate(75 134)"><circle r="38" fill="#fff"/><path d="M0-14 13.5-4 8 12H-8L-13.5-4z" fill="#14281d"/><path d="M0-14V-37M13.5-4 35-11M8 12 22 31M-8 12-22 31M-13.5-4-35-11" stroke="#14281d" stroke-width="3"/><path d="M-13-36 0-29 13-36A38 38 0 0 0-13-36M37-6 29 6 32 20A38 38 0 0 0 37-6M-37-6-29 6-32 20A38 38 0 0 1-37-6M-11 36 0 27 11 36" fill="#14281d"/></g>`,
    'Movies': () => paper('#8f1424')+[0,1,2,3,4].map(i=>`<path d="M${i*34-6} 0h17v206h-17z" fill="#b71c30"/>`).join('')+`<path d="M0 0h150v24q-18.7 17-37.5 0-18.7 17-37.5 0-18.7 17-37.5 0Q18.7 41 0 24z" fill="#e8b84a"/><g fill="#ffe08a"><circle cx="48" cy="112" r="14"/><circle cx="70" cy="102" r="16"/><circle cx="94" cy="106" r="15"/><circle cx="106" cy="116" r="11"/><circle cx="80" cy="116" r="14"/></g><path d="M34 116h82l-11 74H45z" fill="#fff6e0"/><path d="M48 116h14l4 74H56zM82 116h14l-6 74H80z" fill="#e4432b"/>`+text(75, 74, 'Limelight',36,'#ffe9b0','Movies'),
    'Video Games': () => paper('#5a2ea6')+`<path d="M0 206V150h22v-18h22v18h20v20h22v-34h22v16h22v-20h20v74z" fill="#6f3fc4"/>`+text(75, 46, 'Press',20,'#7ff0c8','VIDEO')+text(75, 72, 'Press',20,'#7ff0c8','GAMES')+`<g transform="rotate(-9 75 130)"><path d="M42 102h66c24 0 32 48 30 62-2 16-20 18-30 4l-8-11H50l-8 11c-10 14-28 12-30-4-2-14 6-62 30-62z" fill="#fff"/><path d="M42 114h10v9h9v10h-9v9H42v-9h-9v-10h9z" fill="#1b1a1d"/><circle cx="98" cy="136" r="6.5" fill="#ffc22e"/><circle cx="110" cy="123" r="6.500" fill="#f2688f"/></g>`,
    'World Geography': () => paper('#f6b93b')+`<circle cx="75" cy="136" r="58" fill="#147d86"/><g fill="#8fd18a"><path d="M36 96q18-14 34-12 6 12-6 18-2 14-14 14-8 12-18 6-8-10 4-26z"/><path d="M60 130q20-4 28 10-2 18-14 22-4 14-10 12-10-24-4-44z"/><path d="M100 92q20 6 28 28-8 14-20 6-16-2-14-16 0-12 6-18z"/><path d="M104 150q14-6 20 2-6 18-20 22-6-12 0-24z"/></g><path d="M17 136h116M75 78v116" stroke="#0f6169" stroke-width="2.500"/><ellipse cx="75" cy="136" rx="29" ry="58" fill="none" stroke="#0f6169" stroke-width="2.500"/>`+text(75, 38, 'Alfa',23,'#7a2f12','WORLD')+text(75, 62, 'Alfa',18,'#7a2f12','Geography'),
    'Science': () => paper('#ffd23f')+`<circle cx="75" cy="206" r="96" fill="#ffbf1f"/><path d="M58 78h34v8h-5v30l34 60q6 16-12 16H41q-18 0-12-16l34-60V86h-5z" fill="#fff"/><path d="M50 142q12-8 25 0t25 0l19 34q4 12-9 12H40q-13 0-9-12z" fill="#e4432b"/><g fill="#ff9d8c"><circle cx="58" cy="166" r="7"/><circle cx="82" cy="174" r="5"/><circle cx="94" cy="160" r="4"/></g><circle cx="75" cy="120" r="5" fill="#e4432b"/>`+text(75, 54, 'Anton',40,'#1b1a1d','SCIENCE'),
    'Biology': () => {
      let a = '', b = '', r = '';
      for (let y = 78; y <= 206; y += 2) {
        const p = (y - 78) / 64 * Math.PI * 1.35;
        a+=`${a?'L':'M'}${(75+34*Math.sin(p)).toFixed(1)} ${y}`;b+=`${b?'L':'M'}${(75-34*Math.sin(p)).toFixed(1)} ${y}`;if((y-78)%12==6)r+=`<path d="M${(75+34*Math.sin(p)).toFixed(1)} ${y}H${(75-34*Math.sin(p)).toFixed(1)}" stroke="#fff" stroke-width="5"/>`
      }
      return paper('#bfe3b0')+`<circle cx="132" cy="120" r="46" fill="#a5d592"/><circle cx="16" cy="180" r="38" fill="#a5d592"/>${r}<path d="${a}" fill="none" stroke="#1f6b45" stroke-width="10"/><path d="${b}" fill="none" stroke="#f2688f" stroke-width="10"/>`+text(75, 53, 'Shrikhand',31,'#1f6b45','Biology')},
    'AI & Tech': () => paper('#17181d')+`<g stroke="#35e0c0" stroke-width="5">${[0,1,2,3].map(i=>`<path d="M${51+i*16} 84v112M19 ${116+i*16}h112"/>`).join('')}</g><rect x="35" y="100" width="80" height="80" rx="12" fill="#35e0c0"/><rect x="46" y="111" width="58" height="58" rx="6" fill="#17181d"/><circle cx="64" cy="134" r="6" fill="#fff"/><circle cx="86" cy="134" r="6" fill="#fff"/><path d="M62 151h26" stroke="#fff" stroke-width="5" stroke-linecap="round"/>`+text(75, 40, 'Rubik Mono',25,'#fff','AI &amp;')+text(75, 67, 'Rubik Mono',25,'#fff','TECH'),
    'Cricket': () => paper('#8fd3f0')+`<path d="M0 158h150v48H0z" fill="#3f9b4d"/><path d="M36 158h78l22 48H14z" fill="#e6cc94"/><g fill="#fff"><rect x="46" y="86" width="9" height="86" rx="3"/><rect x="70.500" y="86" width="9" height="86" rx="3"/><rect x="95" y="86" width="9" height="86" rx="3"/></g><path d="M47 80h28M78 72l26 6" stroke="#e08a1e" stroke-width="7" stroke-linecap="round"/><circle cx="118" cy="122" r="17" fill="#c4232c"/><path d="M106 112q12 8 12 27M111 107q13 9 13 30" fill="none" stroke="#fff" stroke-width="2" stroke-dasharray="3 2.500"/>`+text(75, 50, 'Righteous',34,'#14315c','Cricket'),
    'General Knowledge': () => paper('#ff9e80')+`<circle cx="75" cy="120" r="64" fill="#ffb59c"/>`+text(75, 178, 'Bowlby',150,'#8a1c3b','?')+text(75, 32, 'Bowlby',17,'#8a1c3b','GENERAL')+text(75, 52, 'Bowlby',17,'#8a1c3b','Knowledge'),
  };

  // background, pattern, lettering
  const PALETTES = [
    ['#13235b', '#2643a6', '#ffd9a0'], ['#e4432b', '#c42f1a', '#ffe9b0'], ['#ffc22e', '#ffae00', '#7a2412'],
    ['#1f6b45', '#2b8a5a', '#ffe08a'], ['#f2688f', '#e24b78', '#2b1526'], ['#efe0c4', '#e2cda5', '#b23a1c'],
    ['#5a2ea6', '#6f3fc4', '#ffd166'], ['#8fd3f0', '#6cc0e4', '#14315c'], ['#17181d', '#2a2c35', '#ff8f5a'],
    ['#bfe3b0', '#a3d391', '#14523a'],
  ];

  // font, average letter width, capitals only
  const LETTERING = [
    ['Abril', 0.56, false], ['Bungee', 0.74, true], ['Alfa', 0.68, false], ['Anton', 0.47, true], ['Righteous', 0.6, false],
    ['Shrikhand', 0.6, false], ['Bowlby', 0.78, true], ['Lobster', 0.46, false], ['Limelight', 0.62, false],
  ];

  const repeat = (n, draw) => Array.from({ length: n }, (_, i) => draw(i)).join('');
  const ray = (i) => {
    const point = (k) => `${(75 + 260 * Math.cos(k * Math.PI / 6)).toFixed(1)} ${(128 + 260 * Math.sin(k * Math.PI / 6)).toFixed(1)}`;
    return `M75 128L${point(i)}L${point(i + 0.5)}z`;
  };
  const PATTERNS = [
    (c) => [128, 98, 68].map((r, i) => `<circle cx="75" cy="206" r="${r}" fill="${i % 2 ? 'none' : c}" stroke="${c}" stroke-width="10"/>`).join(''),
    (c) => repeat(9, (i) => `<path d="M${i * 38 - 150} 206L${i * 38 + 56} 0h18L${i * 38 - 132} 206z" fill="${c}"/>`),
    (c) => repeat(48, (i) => `<circle cx="${12 + i % 6 * 25}" cy="${12 + Math.floor(i / 6) * 26}" r="6" fill="${c}"/>`),
    (c) => repeat(12, (i) => `<path d="${ray(i)}" fill="${c}"/>`),
    (c) => repeat(4, (i) => `<path d="M0 ${104 + i * 30}q18.700-16 37.500 0t37.500 0 37.500 0 37.500 0v14H0z" fill="${c}"/>`),
    (c) => `<circle cx="75" cy="130" r="58" fill="${c}"/>`,
  ];

  // Which picture suits a typed topic. First match wins, so put the specific
  // words first. No match is fine: the cover is lettering only.
  const PICTURES = [
    [/\b(formula ?(1|one)|f1|grand prix|nascar|motogp|racing)\b/, 'flag-checkered'],
    [/\b(ipl|cricket|baseball)\b/, 'baseball'], [/\b(nba|basketball)\b/, 'basketball'],
    [/\b(nfl|super bowl|american football|rugby)\b/, 'football'], [/\b(tennis|wimbledon|badminton)\b/, 'tennis-ball'],
    [/\bvolleyball\b/, 'volleyball'], [/\b(fifa|premier league|champions league|world cup|messi|ronaldo|soccer|la liga)\b/, 'soccer-ball'],
    [/\b(gym|fitness|bodybuilding|workout)\b/, 'barbell'], [/\b(olympics?|athletics|marathon|running)\b/, 'person-simple-run'],
    [/\b(swimming|diving)\b/, 'swimming-pool'], [/\b(cycling|bicycles?|tour de france)\b/, 'bicycle'], [/\bchess\b/, 'horse'],
    [/\b(bollywood|hollywood|movies?|films?|cinema|marvel|avengers|disney|pixar|oscars?|star wars|james bond|actors?)\b/, 'film-slate'],
    [/\b(tv|television|sitcoms?|series|netflix|breaking bad|game of thrones|the office|stranger things)\b/, 'television-simple'],
    [/\b(k-?pop|singers?|pop music|taylor swift|bts|rappers?|hip ?hop|songs?|lyrics)\b/, 'microphone-stage'],
    [/\b(piano|beethoven|mozart)\b/, 'piano-keys'], [/\b(guitars?|rock music|rock bands?|metallica|the beatles)\b/, 'guitar'],
    [/\b(music|musicians?|classical|jazz)\b/, 'music-notes'],
    [/\b(anime|naruto|one piece|dragon ball|theatre|theater|drama|shakespeare|comedy)\b/, 'mask-happy'],
    [/\b(minecraft|fortnite|roblox|gta|pok[eé]mon|nintendo|playstation|xbox|gaming|esports|video games?)\b/, 'game-controller'],
    [/\b(harry potter|novels?|books?|literature|poetry|authors?|poets?|grammar)\b/, 'book-open'],
    [/\b(ghosts?|horror|halloween|haunted|paranormal)\b/, 'ghost'], [/\b(pirates?|crime|murder)\b/, 'skull'],
    [/\b(egypt|rome|roman|greece|greek|ancient|mythology|philosophy|economics?|banking|banks?)\b/, 'bank'],
    [/\b(world war|wars?|military|army|armies|samurai|vikings?|knights?|battles?|mahabharata|ramayana)\b/, 'sword'],
    [/\b(medieval|castles?|middle ages)\b/, 'castle-turret'], [/\b(kings?|queens?|royal|royalty|empires?|mughals?|monarchs?)\b/, 'crown'],
    [/\b(law|laws|legal|constitution|politics|courts?|government)\b/, 'gavel'], [/\bpolice\b/, 'police-car'],
    [/\b(history|historical|independence|freedom fighters?)\b/, 'scroll'],
    [/\b(dinosaurs?|fossils?|jurassic|archaeology|skeleton)\b/, 'bone'],
    [/\b(rockets?|nasa|isro|spacecraft|astronauts?|moon landing)\b/, 'rocket-launch'],
    [/\b(planets?|black holes?|stars|galaxy|galaxies|solar system|universe|astronomy|space)\b/, 'planet'],
    [/\b(machine learning|artificial intelligence|ai|robots?|robotics|chatgpt)\b/, 'robot'],
    [/\b(python|java|javascript|coding|programming|html|software|computers?|computer science|sql|data structures|algorithms)\b/, 'code'],
    [/\b(maths?|mathematics|algebra|calculus|geometry|trigonometry)\b/, 'math-operations'], [/\b(accounting|statistics)\b/, 'calculator'],
    [/\b(chemistry|chemicals?|periodic table|elements)\b/, 'flask'], [/\b(physics|quantum|atoms?|nuclear)\b/, 'atom'],
    [/\b(electricity|electronics|circuits?)\b/, 'lightning'],
    [/\b(human body|anatomy|medicine|medical|doctors?|diseases?|health)\b/, 'stethoscope'], [/\b(psychology|brain|mind|riddles?|logic)\b/, 'brain'],
    [/\b(pharmacy|drugs)\b/, 'pill'], [/\bheart\b/, 'heartbeat'],
    [/\b(business|money|finance|stocks?|investing|crypto|bitcoin|startups?|marketing)\b/, 'currency-dollar'],
    [/\b(dogs?|puppies|puppy)\b/, 'dog'], [/\b(cats?|kittens?|lions?|tigers?)\b/, 'cat'], [/\b(birds?|eagles?|penguins?)\b/, 'bird'],
    [/\b(fish|sharks?|marine life)\b/, 'fish'], [/\b(horses?)\b/, 'horse'], [/\bbutterfl(y|ies)\b/, 'butterfly'],
    [/\b(insects?|bugs|spiders?|ants|bees)\b/, 'bug'], [/\b(farms?|farming|agriculture|cows?)\b/, 'cow'],
    [/\b(animals?|wildlife|pets?|zoo|mammals?)\b/, 'paw-print'],
    [/\b(oceans?|seas?|rivers?|lakes?|water|surfing)\b/, 'waves'], [/\b(ships?|boats?|titanic|navy)\b/, 'boat'],
    [/\b(mountains?|himalayas?|everest|hiking|trekking|volcano(es)?)\b/, 'mountains'], [/\b(forests?|trees?|jungles?|amazon)\b/, 'tree'],
    [/\b(beaches|beach|islands?|goa|hawaii)\b/, 'tree-palm'], [/\b(flowers?|yoga|buddhism)\b/, 'flower-lotus'],
    [/\b(plants?|gardening|botany)\b/, 'plant'], [/\b(nature|environment|ecology|climate change)\b/, 'leaf'],
    [/\b(weather|climate|seasons?|monsoon)\b/, 'cloud-sun'],
    [/\b(countries|country|capitals?|geography|travel|continents?|world|europe|asia|africa|america)\b/, 'globe-hemisphere-east'],
    [/\bflags?\b/, 'flag'], [/\b(cities|city|architecture|skyscrapers?|new york|mumbai|delhi|london|tokyo|paris)\b/, 'buildings'],
    [/\b(planes?|airplanes?|aeroplanes?|aviation|airlines?|flight)\b/, 'airplane'], [/\b(trains?|railways?|metro)\b/, 'train'],
    [/\b(motorcycles?|motorbikes?|bikes?)\b/, 'motorcycle'], [/\b(cars?|automobiles?|supercars?|ferrari|bmw|tesla)\b/, 'car-profile'],
    [/\bcoffee\b/, 'coffee'], [/\b(pizza|italian food|italian cuisine)\b/, 'pizza'], [/\b(burgers?|fast food|mcdonald'?s)\b/, 'hamburger'],
    [/\b(ice cream|desserts?)\b/, 'ice-cream'], [/\b(cakes?|baking|birthday)\b/, 'cake'], [/\b(fruits?|vegetables?)\b/, 'orange'],
    [/\b(food|foods|cooking|recipes?|cuisine|spices?|biryani)\b/, 'cooking-pot'], [/\b(wine|drinks|cocktails?)\b/, 'wine'],
    [/\b(sneakers?|shoes|nike|adidas)\b/, 'sneaker'], [/\b(fashion|dresses|clothes|clothing)\b/, 'dress'],
    [/\b(watches|watch brands)\b/, 'watch'], [/\b(photography|cameras?)\b/, 'camera'],
    [/\b(art|paintings?|painters?|picasso|van gogh|drawing|design)\b/, 'paint-brush'],
    [/\b(languages?|english|hindi|spanish|french|vocabulary|words)\b/, 'translate'], [/\b(festivals?|diwali|holi|christmas|party)\b/, 'balloon'],
    [/\b(love|relationships?|romance|valentine'?s?)\b/, 'heart'], [/\b(superheroes|superhero|batman|superman|spider-?man)\b/, 'shield'],
  ];

  const ALIASES = { geography: 'World Geography', astronomy: 'Space & Astronomy' };

  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const plain = (s) => String(s || '').trim().toLowerCase().replace(/&/g, 'and').replace(/\s+/g, ' ');
  const BY_NAME = Object.fromEntries(Object.keys(DRAWN).map((name) => [plain(name), name]));

  function hash(s) {
    let h = 2166136261;
    for (const ch of s) h = Math.imul(h ^ ch.codePointAt(0), 16777619);
    h ^= h >>> 13;
    h = Math.imul(h, 1274126177);
    return (h ^ (h >>> 16)) >>> 0;
  }

  /** Split a name over 1 to 4 lines, whichever lets the letters be biggest. */
  function fitLines(words, letterWidth, height) {
    let best = null;
    for (let count = 1; count <= 4; count++) {
      const longest = Math.max(...words.map((w) => w.length), Math.ceil(words.join(' ').length / count) + 1);
      const lines = [];
      let line = '';
      for (const word of words) {
        const next = `${line} ${word}`.trim();
        if (next.length > longest && line) { lines.push(line); line = word; } else line = next;
      }
      lines.push(line);
      const size = Math.min(46, 128 / (Math.max(...lines.map((l) => l.length)) * letterWidth), height / lines.length);
      if (!best || size > best.size) best = { lines, size };
    }
    return best;
  }

  function autoCover(topic) {
    const key = plain(topic);
    const h = hash(key);
    const [back, shade, ink] = PALETTES[h % PALETTES.length];
    const [font, letterWidth, capitals] = LETTERING[(h >>> 5) % LETTERING.length];
    const pattern = PATTERNS[(h >>> 11) % PATTERNS.length];
    const picture = PICTURES.find(([words]) => words.test(key))?.[1];

    let name = topic.length > 34 ? `${topic.slice(0, 32).replace(/\s+\S*$/, '')}…` : topic;
    if (capitals) name = name.toUpperCase();
    const { lines, size } = fitLines(name.split(/\s+/), letterWidth, picture ? 60 : 150);
    const top = picture ? 20 + size * 0.78 : 103 - (lines.length * size * 1.04) / 2 + size * 0.8;
    return paper(back) + pattern(shade)
      + (picture ? `<svg x="35" y="104" width="80" height="80" viewBox="0 0 256 256" fill="${ink}">${COVER_ICONS[picture]}</svg>` : '')
      + lines.map((l, i) => text(75, (top + i * size * 1.04).toFixed(1), font, size.toFixed(1), ink, esc(l))).join('');
  }

  /** The Quick Pick name a topic stands for, or '' for any other topic. */
  const quickPick = (topic) => BY_NAME[plain(topic)] || ALIASES[plain(topic)] || '';

  /** Cover for any topic, as an <svg>. Size it with CSS. */
  function cover(topic) {
    const clean = String(topic || '').trim() || 'Quiz';
    const drawn = DRAWN[quickPick(clean)];
    return `<svg class="cover" viewBox="0 0 150 206" role="img" aria-label="${esc(clean)}">${drawn ? drawn() : autoCover(clean)}</svg>`;
  }

  // Lettering of the drawn covers, for showing a topic's name outside its cover
  const DRAWN_LETTERING = {
    'Space & Astronomy': ['Monoton', 'SPACE'], Football: ['Bungee', 'FOOTBALL'], Movies: ['Limelight', 'Movies'],
    'Video Games': ['Press', 'VIDEO GAMES'], 'World Geography': ['Alfa', 'Geography'], Science: ['Anton', 'SCIENCE'],
    Biology: ['Shrikhand', 'Biology'], 'AI & Tech': ['Rubik Mono', 'AI & TECH'], Cricket: ['Righteous', 'Cricket'],
    'General Knowledge': ['Bowlby', 'Knowledge'],
  };

  /** A topic's name in its cover's lettering, as { font, name }. */
  function lettering(topic) {
    const drawn = DRAWN_LETTERING[quickPick(topic)];
    if (drawn) return { font: `'Cover ${drawn[0]}'`, name: drawn[1] };
    const [font, , capitals] = LETTERING[(hash(plain(topic)) >>> 5) % LETTERING.length];
    return { font: `'Cover ${font}'`, name: capitals ? topic.toUpperCase() : topic };
  }

  /* ── TOPICS THIS PLAYER HAS TYPED ───────────────────────── */

  const RECENT_KEY = 'forge_recent_topics';

  function recentTopics() {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch (_) { return []; }
  }

  function rememberTopic(topic) {
    if (!topic || quickPick(topic)) return;
    const others = recentTopics().filter((t) => plain(t) !== plain(topic));
    try { localStorage.setItem(RECENT_KEY, JSON.stringify([topic, ...others].slice(0, 6))); } catch (_) {}
  }

  /* ── CHARACTERS ─────────────────────────────────────────── */

  const LINE = 'fill="none" stroke="#2b2f3a" stroke-width="3.5" stroke-linecap="round"';
  const EYES = '<circle cx="-13" r="4.5"/><circle cx="13" r="4.5"/>';
  const FACES = {
    happy: `${EYES}<path d="M-8 9q8 9 16 0" ${LINE}/>`,
    think: `${EYES}<path d="M-19-10l11 3M-6 11h11" ${LINE}/>`,
    wink: `<circle cx="-13" r="4.5"/><path d="M8 0q5-5 10 0M-7 9q7 8 14 0" ${LINE}/>`,
    wow: `${EYES}<ellipse cy="12" rx="4.5" ry="5.500"/>`,
    grin: `<path d="M-18 1q5-6 10 0M8 1q5-6 10 0" ${LINE}/><path d="M-10 7h20q-1 11-10 11T-10 7z"/>`,
    look: `<circle cx="-13" cy="-3" r="9" fill="#fff"/><circle cx="13" cy="-3" r="9" fill="#fff"/><circle cx="-13" cy="-7" r="4.500"/><circle cx="13" cy="-7" r="4.500"/><path d="M-6 13h12" ${LINE}/>`,
    sad: `${EYES}<path d="M-7 14q7-7 14 0" ${LINE}/>`,
    sleep: `<path d="M-18 0q5 5 10 0M8 0q5 5 10 0M-5 11h10" ${LINE}/>`,
  };
  const BLOCKS = {
    red: ['#ef5d50', '#bf3a30'], blue: ['#5fbdf2', '#3190c9'], yellow: ['#ffc53d', '#d99a12'],
    green: ['#3fc49a', '#25936f'], purple: ['#a98be8', '#7a5cc0'], orange: ['#ff9a4d', '#d4701f'],
  };
  const COLORS = Object.keys(BLOCKS);
  const MOODS = ['happy', 'grin', 'wink', 'look', 'wow', 'think'];

  /** A face on its own, for answer tiles. */
  const face = (mood) => `<svg class="face" viewBox="-26 -16 52 40" fill="#2b2f3a" aria-hidden="true">${FACES[mood]}</svg>`;

  /** A block character, `size` px wide. */
  function block(color, mood, size, tilt = 0) {
    const [fill, edge] = BLOCKS[color];
    return `<span class="block" style="--size:${size}px;--fill:${fill};--edge:${edge};${tilt ? `transform:rotate(${tilt}deg)` : ''}">${face(mood)}</span>`;
  }

  /** The same block as SVG, for pictures drawn in code. (x, y) is its top left corner. */
  function blockSvg(color, mood, x, y, size, tilt = 0) {
    const [fill, edge] = BLOCKS[color];
    const box = (dy, paint) => `<rect x="${x}" y="${y + dy}" width="${size}" height="${size}" rx="${size * 0.27}" fill="${paint}"/>`;
    return `<g transform="rotate(${tilt} ${x + size / 2} ${y + size / 2})">${box(size * 0.08, edge)}${box(0, fill)}
      <g transform="translate(${x + size / 2} ${y + size / 2}) scale(${size * 0.72 / 52}) translate(0 -4)" fill="#2b2f3a">${FACES[mood]}</g></g>`;
  }

  /** The character that belongs to a player's name. `mood` overrides their usual face. */
  function avatar(name, size, mood) {
    const h = hash(plain(name) || 'player');
    return block(COLORS[h % COLORS.length], mood || MOODS[(h >>> 8) % MOODS.length], size);
  }

  // Duel reactions travel as emoji (the server only allows these) and show as the sender's character
  const REACTIONS = { '👏': 'happy', '😤': 'think', '🔥': 'wink', '😂': 'grin', '🤯': 'wow' };

  /** The row of reactions to send. `handler` is the name of a global function that takes the emoji. */
  const reactionButtons = (handler) => Object.entries(REACTIONS).map(([emoji, mood]) =>
    `<button aria-label="${emoji}" onclick="${handler}('${emoji}')">${avatar(State.playerName, 38, mood)}</button>`).join('');

  /** Float a reaction up the screen, on your side or your rival's. */
  function floatReaction(emoji, name, mine) {
    const el = document.createElement('div');
    el.className = `reaction-float ${mine ? 'mine' : 'theirs'}`;
    el.innerHTML = avatar(name, 64, REACTIONS[emoji] || 'happy');
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 1600);
  }

  return { reactionButtons, floatReaction, cover, lettering, quickPick, recentTopics, rememberTopic, face, block, blockSvg, avatar };
})();

window.Art = Art;
