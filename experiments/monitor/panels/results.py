def lines(frame, width):
    result = []
    if frame.comparison and "pairs" in frame.comparison:
        names = frame.comparison["solvers"]
        for pair in frame.comparison["pairs"]:
            lead = f"{names[pair['a']]} / {names[pair['b']]}"
            score = f"ΔWA {pair['delta_WA']/1e6:+,.2f} m² · {pair['wins']} thắng {pair['ties']} hòa {pair['losses']} thua"
            result.extend([f"{lead:<32} {score}"] if width >= 33+len(score) else [lead, score])
    elif frame.comparison:
        c = frame.comparison
        delta = f"ΔWA {c['delta_WA']/1e6:+,.2f} m²"
        counts = f"{c['wins']} thắng   {c['ties']} hòa   {c['losses']} thua"
        result.extend([delta + "    " + counts] if len(delta + counts) + 4 <= width else [delta, counts])
    if frame.output:
        result.append(frame.output)
    return result
