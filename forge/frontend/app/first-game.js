/**
 * first-game.js — a new player's first game: five easy questions, played
 * entirely on the phone, so it starts at once and works offline while the
 * server wakes up.
 *
 * It uses the normal game screen by standing in for the server: a stand-in
 * socket in State.ws receives what the game sends, and answers go back through
 * WS._dispatch() in the server's own message shapes. Nothing here pays coins;
 * the welcome gift is claimed from the server on tutorial-summary.html.
 */
const FirstGame = (() => {
  // The right answer comes first here; options are shuffled when asked.
  // Phones show the first six decks.
  const QUESTIONS = {
    'Movies': [
      ['What kind of animal is Nemo in Finding Nemo?', 'A clownfish', 'A turtle', 'A shark', 'A crab'],
      ['Which superhero is Tony Stark?', 'Iron Man', 'Batman', 'Thor', 'Spider-Man'],
      ['Which school does Harry Potter go to?', 'Hogwarts', 'Narnia', 'Rivendell', 'Wakanda'],
      ['Which Toy Story toy is a cowboy?', 'Woody', 'Buzz', 'Rex', 'Hamm'],
      ['Which ship hits an iceberg in the 1997 film by James Cameron?', 'Titanic', 'Black Pearl', 'Poseidon', 'Endurance'],
    ],
    'Football': [
      ['How many players does each team start with?', '11', '9', '10', '12'],
      ['Which colour card sends a player off?', 'Red', 'Yellow', 'Green', 'Blue'],
      ['Who may handle the ball during play?', 'The goalkeeper', 'The striker', 'The captain', 'The defender'],
      ['How long is a normal match, without extra time?', '90 minutes', '60 minutes', '80 minutes', '120 minutes'],
      ["Which country won the men's World Cup in 2022?", 'Argentina', 'France', 'Brazil', 'Croatia'],
    ],
    'Cricket': [
      ['How many players does each team have on the field?', '11', '9', '10', '12'],
      ['How many runs is it when the ball clears the boundary without bouncing?', '6', '4', '3', '8'],
      ['What is it called when a batter is out for no runs?', 'A duck', 'A yorker', 'A googly', 'A maiden'],
      ['What does LBW stand for?', 'Leg before wicket', 'Long ball wide', 'Last ball wicket', 'Low ball wide'],
      ["Which country won the men's 50-over World Cup in 2011?", 'India', 'Sri Lanka', 'Australia', 'England'],
    ],
    'Video Games': [
      ["What colour is Mario's cap?", 'Red', 'Green', 'Blue', 'Yellow'],
      ['Which game has Creepers that blow up?', 'Minecraft', 'Tetris', 'FIFA', 'Pong'],
      ['What kind of animal is Sonic?', 'A hedgehog', 'A fox', 'A cat', 'A rabbit'],
      ['Which company makes the PlayStation?', 'Sony', 'Nintendo', 'Microsoft', 'Sega'],
      ['What do you fit together in Tetris?', 'Falling blocks', 'Coloured sweets', 'Playing cards', 'Train tracks'],
    ],
    'Space & Astronomy': [
      ['Which planet is known as the Red Planet?', 'Mars', 'Venus', 'Saturn', 'Neptune'],
      ['What is at the centre of our solar system?', 'The Sun', 'The Moon', 'Earth', 'Jupiter'],
      ['Which is the biggest planet in our solar system?', 'Jupiter', 'Earth', 'Mars', 'Mercury'],
      ['Which galaxy do we live in?', 'The Milky Way', 'Andromeda', 'Whirlpool', 'Sombrero'],
      ['Who was the first person to walk on the Moon?', 'Neil Armstrong', 'Buzz Aldrin', 'Yuri Gagarin', 'Sally Ride'],
    ],
    'General Knowledge': [
      ['Which is the tallest animal in the world?', 'The giraffe', 'The elephant', 'The camel', 'The ostrich'],
      ['How many days are there in a leap year?', '366', '365', '364', '360'],
      ['Which instrument usually has 88 keys?', 'The piano', 'The flute', 'The violin', 'The guitar'],
      ['Which metal is liquid at room temperature?', 'Mercury', 'Iron', 'Gold', 'Copper'],
      ['Who painted the Mona Lisa?', 'Leonardo da Vinci', 'Pablo Picasso', 'Vincent van Gogh', 'Claude Monet'],
    ],
    'World Geography': [
      ['Which city has the Eiffel Tower?', 'Paris', 'Rome', 'London', 'Madrid'],
      ['What is the capital of Japan?', 'Tokyo', 'Seoul', 'Beijing', 'Bangkok'],
      ['Which is the largest ocean?', 'The Pacific', 'The Atlantic', 'The Indian', 'The Arctic'],
      ['Which continent is Brazil in?', 'South America', 'Africa', 'Europe', 'Asia'],
      ['Which is the highest mountain above sea level?', 'Mount Everest', 'K2', 'Kilimanjaro', 'Mont Blanc'],
    ],
    'Science': [
      ['What is H2O better known as?', 'Water', 'Salt', 'Sugar', 'Air'],
      ['Which force pulls things towards the ground?', 'Gravity', 'Friction', 'Magnetism', 'Electricity'],
      ['Which gas in the air do we need to stay alive?', 'Oxygen', 'Helium', 'Neon', 'Argon'],
      ['At sea level, at what temperature does water boil?', '100°C', '50°C', '75°C', '200°C'],
      ['What is the centre of an atom called?', 'The nucleus', 'The electron', 'The molecule', 'The crystal'],
    ],
    'AI & Tech': [
      ['What does AI stand for?', 'Artificial intelligence', 'Automatic internet', 'Advanced input', 'Active interface'],
      ['Which company makes the iPhone?', 'Apple', 'Samsung', 'Google', 'Sony'],
      ['What does "www" stand for in a web address?', 'World Wide Web', 'Wide Web World', 'World Web Window', 'Web Without Wires'],
      ['Which company makes ChatGPT?', 'OpenAI', 'Netflix', 'Nintendo', 'Spotify'],
      ['How many bits are in a byte?', '8', '2', '10', '100'],
    ],
    'Biology': [
      ['Which organ pumps blood around your body?', 'The heart', 'The liver', 'The lungs', 'The brain'],
      ['How many legs does a spider have?', '8', '6', '10', '12'],
      ['Which is the largest animal alive today?', 'The blue whale', 'The elephant', 'The giraffe', 'The great white shark'],
      ['What do bees collect from flowers to make honey?', 'Nectar', 'Sap', 'Seeds', 'Dew'],
      ['How do plants make food from sunlight?', 'Photosynthesis', 'Digestion', 'Hibernation', 'Evaporation'],
    ],
  };

  const TIME_LIMIT_MS = 30000;
  const REVEAL_MS = 2600;
  const HELP_FROM = 2;  // 50/50 is handed over on the third question

  let on = false, questions, index, right, scores, streak, correct, timer, halves;

  const later = (fn, ms) => { clearTimeout(timer); timer = setTimeout(fn, ms); };
  const tell = (type, data) => WS._dispatch({ type, data });

  function shuffle(list) {
    const out = [...list];
    for (let i = out.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [out[i], out[j]] = [out[j], out[i]];
    }
    return out;
  }

  /** Play the first game on one of `decks`. */
  async function start(topic) {
    stop();
    on = true;
    questions = QUESTIONS[topic];
    index = -1; streak = 0; correct = 0; halves = 1; right = null;
    const name = ensurePlayerName();
    scores = { [name]: 0 };
    WS._pending = {};
    Object.assign(State, {
      _inTutorial: true, roomCode: 'FIRST', isHost: true, playMode: 'solo', players: [name], topic,
      mode: 'easy', timeLimitMs: TIME_LIMIT_MS, totalQ: questions.length, scores, resultStats: null,
      ws: { readyState: WebSocket.OPEN, send: receive, close: stop },
    });
    Analytics.track('tutorial_started', { topic });
    await goTo('game', true);
    if (on) next();
  }

  /** Also called by anything that closes State.ws: leaving, or joining a friend's room. */
  function stop() {
    clearTimeout(timer);
    if (!on) return;
    on = false;
    State._inTutorial = false;
    State.roomCode = '';
    State.isHost = false;
    State.ws = null;
  }

  function next() {
    index++;
    if (index >= questions.length) return finish();
    const [text, answer, ...wrong] = questions[index];
    const options = shuffle([answer, ...wrong]);
    right = options.indexOf(answer);
    tell('QUESTION', { index, text, options, time_limit_ms: TIME_LIMIT_MS, phase: 'question' });
    later(() => reveal(null, TIME_LIMIT_MS), TIME_LIMIT_MS + 300);
  }

  function receive(message) {
    const { action, choice, time_ms: timeMs, powerup_id: powerup } = JSON.parse(message);
    if (right === null) return;
    if (action === 'answer') later(() => reveal(choice, timeMs), 250);
    if (action === 'use_powerup' && powerup === 'fifty_fifty' && halves > 0) {
      halves--;
      tell('POWERUP_5050', { remove: shuffle([0, 1, 2, 3].filter((i) => i !== right)).slice(0, 2) });
    }
  }

  function reveal(choice, timeMs) {
    const name = State.playerName;
    const isRight = choice === right;
    streak = isRight ? streak + 1 : 0;
    correct += isRight;
    // The server's score: 1000 for an instant answer down to 500, half as much again from 3 in a row
    const speed = 1000 - 500 * Math.min(1, Math.max(0, timeMs) / TIME_LIMIT_MS);
    const points = isRight ? Math.floor(Math.floor(speed) * (1 + Math.floor(streak / 3) * 0.5)) : 0;
    scores = { [name]: scores[name] + points };
    tell('ANSWER_REVEAL', {
      phase: 'answer_reveal', correct_index: right, scores, streaks: { [name]: streak }, points_gained: { [name]: points },
    });
    right = null;
    later(next, REVEAL_MS);
  }

  function finish() {
    const name = State.playerName;
    tell('GAME_OVER', {
      final_scores: scores, correct_answers: { [name]: correct }, total_questions: questions.length, play_mode: 'solo',
      accuracy_percentages: { [name]: Math.round(100 * correct / questions.length) },
    });
  }

  return {
    decks: Object.keys(QUESTIONS),
    start, stop,
    isOn: () => on,
    /** What the player has to use on this question, like State.user.powerups. */
    powerups: () => (index >= HELP_FROM ? { fifty_fifty: halves } : {}),
    questionTip: (i) => (i === 0 ? 'Tap the right answer. Faster answers score more.'
      : i === HELP_FROM && halves ? 'Stuck? 50/50 takes away two wrong answers.' : ''),
    revealTip: (inARow) => (inARow === 2 ? 'Two in a row! One more for bonus points.'
      : inARow === 3 ? 'Three in a row! Bonus points until you miss.' : ''),
  };
})();
