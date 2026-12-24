EVAL = [
    # direct: the answer is clearly in one section
    {"q": "How long do I have to file a damage claim?", "section": "1.4",
         "must_include": ["60"]},
    {"q": "What proof of value do I need?", "section": "3.2",
     "must_include": ["credit card", "repair"]},
    {"q": "Can I appeal a denied claim?", "section": "6.2",
     "must_include": ["30"]},
    {"q": "Who can file a claim for a lost package?", "section": "1.3"},
    {"q": "Can I file a claim online?", "section": "1.5"},
    {"q": "Do I need to keep the damaged box?", "section": "2.0"},
    {"q": "What counts as proof that I bought insurance?", "section": "3.1"},
    {"q": "My frozen food spoiled in the mail, will USPS pay?", "section": "4.3"},
    {"q": "Both the sender and receiver filed a claim, who gets paid?", "section": "5.5"},
    {"q": "USPS found my lost package after paying me, what happens?", "section": "5.7"},

    # reworded: same answers, different words
    {"q": "My box arrived crushed, how long do I have?", "section": "1.4"},
    {"q": "I received a damaged item, what is the deadline for filing a claim?", "section": "1.4"},
    {"q": "What documentation do I need to prove the value of my lost package?", "section": "3.2"},
    {"q": "I was denied a claim, can I request a review?", "section": ["6.2", "6.3"]},
    # not covered: should get the "I couldn't find that" reply
    {"q": "Does USPS offer insurance for international shipments?", "section": None},
    {"q": "What is the maximum weight for a USPS package?", "section": None},
    {"q": "How do I track my USPS package?", "section": None},
    {"q": "Does FedEx refund late packages?", "section": None},
    {"q": "What weather is it outside today?", "section": None},
]