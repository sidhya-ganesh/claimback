import re

def clean_text(text):
    kept = []
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("Domestic Mail Manual"):
            continue #header line 1
        if re.fullmatch(r'[\d.]+', s):
            continue #"609" or "609.1.2.3" type
        if s.startswith("Filing Indemnity Claims for Loss or Damage:"):
            continue # header line 4
        kept.append(line)
    return "\n".join(kept)

def split_long_paragraph(p, max_chars):
    # if p fits, return [p]
    if len(p) <= max_chars:
        return [p]

    # Split at sentence-ending punctuation while preserving the punctuation.
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', p) if s.strip()]
    pieces = []
    current_piece = ""

    for sentence in sentences:
        # A sentence that is itself too long must be cut into fixed-size pieces.
        if len(sentence) > max_chars:
            if current_piece:
                pieces.append(current_piece)
                current_piece = ""
            pieces.extend(sentence[i:i + max_chars] for i in range(0, len(sentence), max_chars))
        elif current_piece and len(current_piece) + 1 + len(sentence) <= max_chars:
            current_piece += " " + sentence
        else:
            if current_piece:
                pieces.append(current_piece)
            current_piece = sentence

    if current_piece:
        pieces.append(current_piece)

    return pieces

def chunk_text(text, max_chars=500, overlap=100):
    #split at section headings (lines that start with a number and a period)
    sections = re.split(r'\n(?=\d+\.\d+(?:\.\d+)? [A-Z])', text)

    #break any too-long paragraphs into smaller pieces
    pieces = []
    for s in sections:
        pieces.extend(split_long_paragraph(s, max_chars))
    
    # go through the paragraphs, adding each one to a current chunk
    chunks = []
    for p in pieces:
        if not chunks: # if there are no chunks yet, start the first one
            chunks.append(p) 
        else: # if there are already chunks, check if adding the next paragraph would go over max_chars
            current_chunk = chunks[-1] # get the last chunk
            if len(current_chunk) + len(p) + 2 <= max_chars:  # +2 for the two newlines
                chunks[-1] += "\n\n" + p # add the paragraph to the current chunk
            else:
                # Save the current chunk and start a new one with overlap
                overlap_text = current_chunk[-overlap:]
                overlap_text = overlap_text[overlap_text.find(" ") + 1:]
                chunks.append(overlap_text + "\n\n" + p) # start a new chunk with the last `overlap` characters of the old one

    # 5. return the list of chunks
    return chunks

if __name__ == "__main__":
    # test 1: numbers stay whole
    test = split_long_paragraph("See section 609.4.1 for details. The fee is $5.00 per item. " * 20, 500)
    print(test[0])
    print("longest piece:", max(len(t) for t in test))

    # test 2: the real USPS file
    with open("data/ups_claims.txt") as f:
        text = f.read()
        print("characters in file", len(text))
    text = clean_text(text)
    chunks = chunk_text(text)
    print(len(chunks), "chunks")
    print("longest chunk:", max(len(c) for c in chunks))
    for c in chunks[:3]:
        print("---")
        print(c)

