import csv, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
r = list(csv.DictReader(open("pe_sweep/pe_sweep.csv")))
P = [int(x["P"]) for x in r]; cf = [int(x["cong_thuc"]) for x in r]
C = 3117118  # chu kỳ trước lõi OC-SVM (Bảng 3-3), T = C + 1 + T_OCSVM
print("P | G | chu ky OCSVM | us@63MHz | T ca chuoi | ms | MULT | LUT+ALU | DFF")
for x, c in zip(r, cf):
    T = C + 1 + c
    print(f"{x['P']:>2} | {x['G']:>2} | {c:>5} | {c/63:6.2f} | {T} | {T/63e3:.3f} | {x['MULT']} | {int(x['LUT'])+int(x['ALU'])} | {x['DFF']}")
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.8))
a.plot(P, [c/63 for c in cf], "o-", color="#1f4e79"); a.set_xlabel("Số PE (P)"); a.set_ylabel("Độ trễ lõi OC-SVM (µs)")
a.set_xticks(P); a.grid(alpha=.3)
for p, c in zip(P, cf): a.annotate(f"{c/63:.2f}".replace(".", ","), (p, c/63), textcoords="offset points", xytext=(4, 6), fontsize=9)
b.plot(P, [int(x["MULT"]) for x in r], "s-", color="#a83232", label="Bộ nhân")
b.set_xlabel("Số PE (P)"); b.set_ylabel("Số bộ nhân", color="#a83232"); b.set_xticks(P); b.grid(alpha=.3)
b2 = b.twinx(); b2.plot(P, [int(x["LUT"])+int(x["ALU"]) for x in r], "o--", color="#1f4e79"); b2.set_ylabel("LUT + ALU", color="#1f4e79")
fig.tight_layout(); fig.savefig("pe_sweep.png", dpi=200)
