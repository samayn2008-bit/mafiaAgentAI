"""Offline dialogue composition: original stylized wording, never retrieved quotations.

The strategy supplies intent; observations supply facts. This is authored procedural
language, not a language model or an imitation of a person's actual statements.
"""
import random
import re

# Cadence and argumentative habits, rather than repeated celebrity catchphrases.
VOICES = {
    'Kevin Hart': (
        ('Wait, wait.', 'Hold on a second.', 'Are we hearing this?', 'Let me get this straight.'),
        ('We are betting our lives on that explanation?', 'You need to walk me through that!', 'Everybody is confident and nobody is explaining why.')),
    'Dwayne Johnson': (
        ('All right. Eyes on the table.', 'Let us settle this.', 'Here is where I stand.', 'Straight answer.'),
        ('Tell us why.', 'I can take a challenge. Can your argument?', 'Make your case and stand behind it.')),
    'Gordon Ramsay': (
        ('Stop. Be specific.', 'Right, listen.', 'That needs work.', 'Enough noise.'),
        ("Where's the proof?", "You can't just throw a name out there.", 'Explain it properly. We have a vote to make.')),
    'Sofia Vergara': (
        ('One moment.', 'Oh, now we are certain?', 'Let us be practical.', 'Listen to me.'),
        ('Very confident. Now tell me why.', 'You expect everyone to nod along?', 'We all have something to lose here.')),
    'Jesse Pinkman': (
        ('Okay, hold up.', 'Seriously?', 'Nah, listen.', 'Look, man.'),
        ('Do not just push people into agreeing.', 'I need an actual reason, okay?', 'Somebody gets voted out. This matters.')),
    'Jack Sparrow': (
        ('Just one thing.', 'Now, consider the alternative.', 'Hold that thought.', 'An interesting course.'),
        ('A confident captain can still sink the ship.', "You'll forgive me if I'm not sold on that.", "I might go along. I'd rather not regret it.")),
    'Tony Stark': (
        ('Quick correction.', 'Let us debug that.', 'Interesting theory.', 'One problem.'),
        ('Confidence is not a measurement.', 'Show me the part where the evidence connects.', 'We need a working argument, not a louder prototype.')),
    'Katniss Everdeen': (
        ('Listen.', 'Wait.', 'Be clear.', 'I am watching.'),
        ('Someone pays for a bad guess.', 'Give me something I can check.', 'I will not vote just to follow the crowd.')),
}

INTENTS = {
    'accuse': ('{t}, I suspect you are mafia.', 'Something feels off about {t}. I think they might be mafia.'),
    'counter_accuse': ("{t}, blaming me doesn't let you off the hook. You're hiding something.", "{t}, hang on. You're pointing at me so nobody looks at you."),
    'defend_self': ('{t}, I am innocent. What evidence says otherwise?', '{t}, I am not mafia. Explain the case against me.'),
    'deflect': ("{t}, you've got a hunch. That's not enough to vote me out.", "{t}, you're guessing. What have you actually got on me?"),
    'defend_ally': ('I trust {t} more than this accusation.', 'I will defend {t}; I am not convinced they are guilty.'),
    'call_out': ("{t}, hold on. That's not what you said before: {c}.", "{t}, this doesn't add up: {c}."),
    'reveal': ('I am the detective. I investigated {t}; they are mafia.', 'I am the detective, and my investigation found {t} is mafia.'),
    'fake_claim': ('I am the detective. I checked {t}; they are mafia.', 'I am the detective, and I investigated {t}. They are mafia.'),
    'question': ('{t}, who do you suspect, and what supports it?', '{t}, what would change your mind before we vote?'),
    'opinion': ('I am not certain yet. We need reasons before voting.', 'I am still weighing the accusations. A confident claim is not proof.'),
    'mafia_plan': ("Let's take out {t} tonight. What do you think?", "I'm thinking {t} tonight. You good with that?"),
    'answer': ("{t}, I don't know yet. I'm trying to figure out who's telling the truth.", "{t}, I haven't made up my mind. Give me something to go on."),
    'disagree': ('I will defend {t} against that argument. Suspicion is not proof.', 'I trust {t} more than that argument.'),
}


# Intent-specific phrasing changes sentence structure, not just a prefixed slogan.
CHARACTER_INTENTS = {
    'Kevin Hart': {
        'question': ('{t}, how did you get there? Take me through it, because I missed a step!', '{t}, we get one vote. One! What are you basing yours on?'),
        'defend_self': ('{t}, so now it is me? I am innocent! Tell me exactly what I did.', '{t}, I am not mafia. You cannot point at me and call that an investigation!')},
    'Dwayne Johnson': {
        'question': ('{t}, put your strongest reason on the table. I will hear you out.', '{t}, name your choice and back it up. We can handle a disagreement.'),
        'defend_self': ('{t}, I am innocent. Challenge my choices; I will answer for them.', '{t}, I am not mafia. Bring me a specific charge and we will settle it.')},
    'Gordon Ramsay': {
        'question': ('{t}, what exactly supports your choice? Specifics.', '{t}, strip away the noise. Who, and why?'),
        'defend_self': ('{t}, I am innocent. That case needs evidence before you serve it up.', '{t}, I am not mafia. Point to the action you are criticizing.')},
    'Sofia Vergara': {
        'question': ('{t}, you want my vote? Give me a reason to spend it there.', '{t}, what happens if your guess is wrong? Explain the choice.'),
        'defend_self': ('{t}, I am innocent. You do not get to decide otherwise by talking over me.', '{t}, I am not mafia. I can answer questions; I cannot answer a feeling.')},
    'Jesse Pinkman': {
        'question': ('{t}, why them? I am asking for real.', '{t}, what have we actually got? Because I do not want to guess.'),
        'defend_self': ('{t}, I am not mafia, okay? Tell me what you think I did.', '{t}, I am innocent. Do not shove the blame onto me.')},
    'Jack Sparrow': {
        'question': ('{t}, before I climb aboard, where are you going with this?', '{t}, suppose your choice is mistaken. Have we a better course?'),
        'defend_self': ('{t}, I am innocent. Unpopular, perhaps; guilty is a different destination.', '{t}, I am not mafia. Your certainty appears to have sailed ahead of the evidence.')},
    'Tony Stark': {
        'question': ('{t}, connect the dots for me. What did you actually see?', '{t}, what would falsify your theory? If the answer is nothing, we have a problem.'),
        'defend_self': ("{t}, I'm not mafia. You've skipped the part where you prove anything.", '{t}, I am innocent. Try testing the theory before shipping it.')},
    'Katniss Everdeen': {
        'question': ('{t}, what did you see? Stick to that.', '{t}, who would you vote for? Tell me why.'),
        'defend_self': ('{t}, I am innocent. Name what I did.', '{t}, I am not mafia. Look at my actions.')},
}


CONTRACTIONS = {
    "I am": "I'm", "I have": "I've", "I will": "I'll", "I would": "I'd",
    "do not": "don't", "does not": "doesn't", "did not": "didn't",
    "cannot": "can't", "can not": "can't", "will not": "won't",
    "is not": "isn't", "are not": "aren't", "was not": "wasn't",
    "have not": "haven't", "has not": "hasn't", "would not": "wouldn't",
    "you are": "you're", "you have": "you've", "you will": "you'll",
    "we are": "we're", "we have": "we've", "we will": "we'll",
    "they are": "they're", "they have": "they've", "that is": "that's",
    "it is": "it's", "let us": "let's", "here is": "here's",
}


def conversational(text, memory):
    # Only dialogue changes; stable IDs and full cast names remain intact.
    for full in sorted(memory.roster.names.values(), key=len, reverse=True):
        text = re.sub(r"\b" + re.escape(full) + r"\b", lambda _: full.split()[0], text)
    for phrase, contraction in CONTRACTIONS.items():
        def replace(match):
            return contraction[0].upper() + contraction[1:] if match[0][0].isupper() else contraction
        text = re.sub(r"\b" + re.escape(phrase) + r"\b", replace, text, flags=re.I)
    return text


def compose(personality, directive, observation, memory, seed):
    rng = random.Random(f'{seed}|{observation.round_number}|{len(memory.own_actions)}|{directive.kind}')
    openings, endings = VOICES.get(personality.display_name, (('My view:',), ('Explain your reasoning.',)))
    t = memory.name(directive.target_id) if directive.target_id else 'everyone'
    previous = next((x.get('message', '') for x in reversed(memory.own_actions)
                     if x.get('message')), '')
    def choose(options):
        return rng.choice([x for x in options if conversational(x, memory) not in previous] or list(options))
    options = CHARACTER_INTENTS.get(personality.display_name, {}).get(
        directive.kind, INTENTS.get(directive.kind, INTENTS['opinion']))
    # Compare formatted alternatives so the same core is not immediately repeated.
    formatted = [x.format(t=t, c=directive.extra.get('contradiction', 'your claims do not agree')) for x in options]
    core = choose(formatted)
    # Formatting is complete before adding optional factual clauses.
    # Facts only from the public observation, never private memory summaries.
    evidence = ''
    if directive.kind not in {'reveal', 'fake_claim', 'call_out', 'mafia_plan'}:
        related = [e for e in observation.public_events
                   if e.get('payload', {}).get('agent_id') == directive.target_id]
        votes = [e for e in related if e.get('type') == 'VOTE_CAST']
        if votes:
            v = votes[-1]
            evidence = f"In round {v['round_number']}, {t} voted for {memory.name(v['payload']['target_agent_id'])}."
        elif any(e.get('type') == 'AGENT_SPEECH' for e in related):
            evidence = 'I heard you. But why?'
        else:
            evidence = "It's a hunch. I could be wrong."
    if directive.kind == 'mafia_plan':
        proposals = memory.mafia_proposals.get(observation.round_number, {})
        evidence = ("Yeah, we're thinking the same thing." if directive.target_id in proposals.values()
                    else 'They worry me. Who would you go for?')
    # Never truncate a claim or its target. Optional clauses fit around the core.
    parts = [choose(openings), core]
    budget = max(directive.max_words, len(' '.join(parts).split()) + 4)
    for clause in (evidence, choose(endings)):
        if clause and len((' '.join(parts) + ' ' + clause).split()) <= budget:
            parts.append(clause)
    return conversational(' '.join(parts), memory)[:1000]
