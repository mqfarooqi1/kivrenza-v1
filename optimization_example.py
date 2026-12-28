"""A 32-choice exact robust optimization model with nontrivial tradeoffs."""
def fixture(n=32):
    scenarios=[dict(id="normal",baseline="0",weight="3/4",floor="0",require_positive=False),
               dict(id="stress",baseline="-1",weight="1/4",floor="0",require_positive=False)]
    items=[dict(id=f"choice-{i:02d}",cost="1",
                effects={"normal":str(2*(n-i)),"stress":str(n-i)}) for i in range(n)]
    return dict(items=items,scenarios=scenarios,budget=str(min(8,n)),
                limits=dict(timeout_ms=120000,max_nodes=20000,max_proof_bytes=1000000))
