from app.agents.state import AgentState

def router(state:AgentState):

    action = state["action"]

    return action
