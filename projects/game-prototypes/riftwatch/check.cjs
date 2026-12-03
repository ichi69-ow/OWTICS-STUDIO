// Regression coverage for deterministic replays, formations and overlapping reward phases.
const assert = require('node:assert/strict');
const E = require('./engine.js');

const s = E.create('KEY-41');
assert.deepEqual(s, E.create('KEY-41'));
assert(E.route(0, false).total > E.route(0, true).total);
assert.deepEqual(E.route(0, true, true), E.route(0, false, true));
const u = s.units[0], v = s.units[1], from = u.pad, to = v.pad;
assert(E.deploy(s, u.id, to));
assert.equal(v.pad, from);
assert(E.deploy(s, u.id, from));
for (let i = 0; i < 2; i++) {
  s.offers[i] = u.id;
  assert(E.buy(s, i));
}
assert.equal(E.star(u), 2);
const plan = JSON.stringify(E.buildQueue(s));
assert(E.shopRoll(s));
assert.equal(JSON.stringify(E.buildQueue(s)), plan);
const snapshot = structuredClone(s);
function fight(state) {
  assert(E.start(state));
  const initialDice = state.dice.filter(Boolean).length;
  assert(E.command(state, 0, 'frost', 0));
  assert.equal(state.dice.filter(Boolean).length, initialDice - 1);
  assert.equal(E.command(state, 0, 'frost', 0), false);
  for (let i = 0; i < 5000 && state.phase === 'battle'; i++) E.tick(state, .05);
  assert.notEqual(state.phase, 'battle');
}
fight(s);
fight(snapshot);
assert.deepEqual(s, snapshot);

const rewards = E.create('ENDING');
Object.assign(rewards, {phase:'won', wave:12});
assert(E.endless(rewards));
assert.equal(rewards.phase, 'draft');
assert.equal(E.chooseRelic(rewards, 'invalid'), false);
assert(E.chooseRelic(rewards, rewards.draft[0]));
assert.equal(rewards.phase, 'route');
assert.equal(rewards.paths.length, 2);
const biome = rewards.paths[1];
assert(E.choosePath(rewards, biome));
assert.equal(rewards.phase, 'prep');
assert.equal(rewards.wave, 13);
assert.equal(rewards.sector, biome);
console.log('Riftwatch checks passed.');
