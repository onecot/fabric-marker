def lines(frame, width):
    result = []
    if frame.comparison:
        c = frame.comparison
        delta = f"ΔWA {c['delta_WA']/1e6:+,.2f} m²"
        counts = f"{c['wins']} thắng   {c['ties']} hòa   {c['losses']} thua"
        result.extend([delta + "    " + counts] if len(delta + counts) + 4 <= width else [delta, counts])
    if frame.output:
        result.append(frame.output)
    return result
