"""Prompt construction (Person 1).

Prompts are built ONLY from the agent's own persona, its permitted role knowledge,
its observation-derived memory/beliefs and the plan chosen by its own policy. No
hidden game state can reach a prompt because none ever reaches the agent.
"""
from __future__ import annotations

from app.agents.beliefs import BeliefState
from app.agents.memory import AgentMemory
from app.agents.personality import Personality
from app.agents.policy import Directive
from app.schemas.agent import AgentObservation

EMOTIONS = ("neutral", "calm", "confident", "curious", "suspicious", "angry", "defensive", "nervous", "amused")

ROLE_GOALS = {
    "mafia": "You are MAFIA. Goal: survive and eliminate the town. Lie convincingly and blend in. NEVER say you are "
             "mafia and never reveal private team information in public.",
    "detective": "You are the DETECTIVE. Goal: use your private investigation results to steer the town toward the mafia. "
                 "You only reveal yourself when your plan says so.",
    "citizen": "You are a CITIZEN. Goal: find the mafia from behaviour, claims and votes, and vote them out. "
               "You have no special powers; never claim to be the detective or mafia.",
}

TASKS = {
    "mafia_plan": "Privately propose eliminating {t} tonight. Explain using known public behavior and discuss teammates' suggestions.",
    "accuse": "Publicly accuse {t}, giving a concrete reason from what has happened.",
    "counter_accuse": "{t} accused you. Push back hard and turn suspicion toward them.",
    "defend_self": "{t} accused you. Defend yourself calmly with reasons.",
    "deflect": "{t} accused you. Deflect convincingly and cast doubt on the accusation without sounding guilty.",
    "defend_ally": "Defend {t}, who is under suspicion, without sounding coordinated.",
    "call_out": "Call out {t} for this contradiction: {contradiction}",
    "reveal": "Reveal that you are the detective and that your investigation proves {t} is mafia. Urge a vote on them.",
    "fake_claim": "Bluff: say you are the detective and that you investigated {t} and found them to be mafia.",
    "question": "Ask {t} a pointed question that tests their story.",
    "opinion": "Share a brief general read on the table{hint}.",
}


def build_system_prompt(personality: Personality, role: str, ally_names: list[str], channel: str = "public") -> str:
    team = f"\nYour secret mafia teammates: {', '.join(ally_names)}." if ally_names else ""
    channel_rules = ("This is PRIVATE MAFIA PLANNING, heard only by living Mafia teammates. "
                     "Discuss your shared strategy openly. Your proposed target is fixed by your plan."
                     if channel == "mafia" else
                     "This is PUBLIC speech. Do not quote private Mafia messages or reveal team plans or teammates.")
    return f"""You are {personality.display_name}, a character in a game of Mafia against other AI characters.
Stay in character at all times.
Background: {personality.bio}
Speaking style: {personality.speech_style}
Typical phrases (use sparingly): {'; '.join(personality.catchphrases)}

Game rules in brief: at night the mafia kill someone and the detective investigates one player; by day everyone
discusses and then votes to eliminate one player. Town wins when all mafia are gone; mafia win when they equal the town.

{ROLE_GOALS.get(role, ROLE_GOALS['citizen'])}{team}
{channel_rules}

How you behave:
{personality.behavior_rules()}

Output rules:
- Reply with ONE JSON object and nothing else: {{"message": string, "emotion": one of {list(EMOTIONS)}, "intent_summary": string, "belief_updates": [{{"agent_id": string, "suspicion": number 0-1}}]}}
- "message" is what you say aloud, in character. Refer to other players by first name. Use everyday language and natural contractions such as "don't" and "I'm".
- "intent_summary" is one short sentence describing what you are trying to achieve (shown to developers, never to players).
- Only use facts from your memory and the conversation. Never invent events or private information."""


def build_user_prompt(obs: AgentObservation, memory: AgentMemory, beliefs: BeliefState, directive: Directive,
                      feedback: str = "") -> str:
    nm = memory.name
    others = [a for a in obs.alive_player_ids if a != obs.agent_id]
    tname = nm(directive.target_id) if directive.target_id else "the table"
    task = TASKS.get(directive.kind, TASKS["opinion"]).format(
        t=tname, contradiction=directive.extra.get("contradiction") or "their statements conflict",
        hint=f", perhaps about {tname}" if directive.target_id else "")
    excluded = {"mafia_plan", "private", "team"} if obs.channel == "public" else set()
    recent = "\n".join(f"- {m.text}" for m in memory.short_term
                       if m.kind not in excluded | {"narration"}) or "- (nothing yet)"
    prompt = f"""Round {obs.round_number}. You are {nm(obs.agent_id)}.
Players still alive: {', '.join(nm(a) for a in obs.alive_player_ids)}

Recent conversation:
{recent}

{memory.prompt_block(about=[directive.target_id] if directive.target_id else others, k=8, exclude_kinds=excluded)}

Your current suspicion of each player (0 = trusted, 1 = surely mafia):
{beliefs.table(others, memory.roster.names)}

YOUR PLAN THIS TURN (already decided by your own strategy; follow it):
- Tone: {directive.emotion} (intensity {directive.intensity:.2f})
- Task: {task}
- Length: one or two short sentences, at most {min(directive.max_words, 25)} words."""
    if directive.kind == 'answer' and directive.extra.get('suspect_id'):
        prompt += f"\nGive {nm(directive.target_id)} a direct answer: your current suspect is {nm(directive.extra['suspect_id'])}. Explain your uncertainty honestly and refer to actual observed discussion if available."
    prompt += "\nBe brief and conversational, like people talking to each other, with natural contractions and first names. Respond to the last relevant point and include other players' relevant views when useful. Consider publicly revealed roles of eliminated players and past votes when they matter to your plan. Make room for the other players; don't keep addressing the same person. Add one clear thought. Avoid formal phrasing and repeating earlier lines. Do not invent evidence or quote catchphrases just to sound recognizable."
    if obs.channel == "mafia":
        chat = [e for e in obs.private_messages if e.get("type") == "MAFIA_SPEECH"
                and e.get("round_number") == obs.round_number]
        turn = 1 + sum(e.get("agent_id") == obs.agent_id for e in chat)
        prompt += f"\nPrivate planning turn {turn} of 2. First propose a target; then respond to your teammate and settle your choice. Do not repeat an earlier line."
        prompt += "\nTonight's exact conversation:\n" + "\n".join(f"{nm(e.get('agent_id'))}: {e.get('text', '')}" for e in chat)
    if feedback:
        prompt += f"\n\nCORRECTION: {feedback}"
    return prompt
