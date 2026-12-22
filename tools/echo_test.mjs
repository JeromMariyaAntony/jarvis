// Checks how JARVIS tells the user's voice from its own (the "voice matching" block in web/app.js).
// Run: node tools/echo_test.mjs [cases.json]   (cases: [{said, heard, user: true|false}])
import { readFileSync } from 'node:fs';
const src = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
const block = src.slice(src.indexOf('// ---- telling the user'), src.indexOf('// ---- end of voice matching ----'));
const { speechNorm, hearing, userTalking } = new Function(block + '; return { speechNorm, hearing, userTalking };')();

const cases = process.argv[2] ? JSON.parse(readFileSync(process.argv[2], 'utf8')) : [
  // JARVIS's own voice, as speech recognition wrote it back
  { said: 'At four thirty there is a holiday gathering you noted down.', heard: 'At 4:30 there is a.', user: false },
  { said: 'The first is at two this afternoon, there in the lab.', heard: '1st at 2:00 this afternoon there.', user: false },
  { said: 'They overlap by about an hour and a half.', heard: 'They overlap by about an hour and a.', user: false },
  { said: 'I missed it the first time. The GLEP celebration is on Monday.', heard: 'I missed it the first time the GLAP celebrate.', user: false },
  { said: 'There is a seminar by Dana Petrowski on Friday.', heard: "Petrosky's seminar", user: false },
  { said: 'Online and ready. What can I do for you?', heard: 'What can I do for you?', user: false },
  { said: 'You have 1,315 unread emails.', heard: 'you have one thousand three hundred fifteen unread', user: false },
  // the user talking over it
  { said: 'At four thirty there is a holiday gathering you noted down.', heard: 'tell me again', user: true },
  { said: 'At four thirty there is a holiday gathering you noted down.', heard: 'no check my work email', user: true },
  { said: 'Your calendar shows two events today.', heard: 'are you there', user: true },
  { said: 'Your calendar shows two events today.', heard: 'what about the second one', user: true, barge: true },
  { said: 'At four thirty there is a holiday gathering you noted down.', heard: "at 4:30 there's a holiday what about the second one", user: true, barge: true, rest: 'what about the second one' },
  { said: 'At four thirty there is a holiday gathering.', heard: "At 4:30 there's a", user: false },
  { said: 'Yep, I am here. What do you need next?', heard: 'What do you need next? Check properly and read all the emails', user: true, rest: 'check properly and read all the emails' },
];
let bad = 0;
for (const c of cases) {
  const h = hearing(c.heard, speechNorm(c.said));
  const loose = userTalking(h, false), strict = userTalking(h, true);
  const ok = loose === c.user && (c.user ? (!c.barge || strict) : !strict) && (!c.rest || h.rest === c.rest);
  if (!ok) bad++;
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${c.user ? 'user' : 'echo'}  user?=${loose} barge-in=${strict}  "${c.heard.slice(0, 60)}"${c.rest ? ` -> "${h.rest}"` : ''}`);
}
console.log(`\n${cases.length - bad}/${cases.length} right`);
process.exit(bad ? 1 : 0);
