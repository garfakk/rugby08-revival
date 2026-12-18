import json,re
keys=list(json.load(open('frozen_keys.json')))
def esc(s): return s.replace('\n','\\n')
P4="Points: 4 a win, 2 a draw, a bonus point for 4 tries and for losing by 7 or less."
fams=[]
# (regex, fr, it, es) with {y} {x} groups
SQ_FR="les vrais matchs, dates et stades, avec l'effectif de la saison {y} de chaque nation (ou le plus proche dans les données)."
SQ_IT="le vere partite, date e stadi, con la rosa della stagione {y} di ogni nazione (o la più vicina nei dati)."
SQ_ES="los partidos, fechas y estadios reales, con la plantilla de la temporada {y} de cada selección (o la más cercana en los datos)."
TAIL={
 "Points: 4 a win, 2 a draw, a bonus point for 4 tries and for losing by 7 or less.":("Points : 4 pour une victoire, 2 pour un nul, un bonus pour 4 essais et pour une défaite de 7 points ou moins.","Punti: 4 per una vittoria, 2 per un pareggio, un bonus per 4 mete e per una sconfitta di 7 o meno.","Puntos: 4 por victoria, 2 por empate, un bonus por 4 ensayos y por perder por 7 o menos."),
 "Points: 2 points a win, 1 a draw, no bonus points (they came in 2017).":("Points : 2 pour une victoire, 1 pour un nul, pas de points de bonus (arrivés en 2017).","Punti: 2 per una vittoria, 1 per un pareggio, niente punti bonus (arrivati nel 2017).","Puntos: 2 por victoria, 1 por empate, sin puntos bonus (llegaron en 2017)."),
 "Points: 4 a win, 2 a draw, a bonus point for 3 tries more than the opponent and for losing by 7 or less.":("Points : 4 pour une victoire, 2 pour un nul, un bonus pour 3 essais de plus que l'adversaire et pour une défaite de 7 points ou moins.","Punti: 4 per una vittoria, 2 per un pareggio, un bonus per 3 mete più dell'avversario e per una sconfitta di 7 o meno.","Puntos: 4 por victoria, 2 por empate, un bonus por 3 ensayos más que el rival y por perder por 7 o menos."),
 "Points: 4 a win, 2 a draw, a bonus point for 4 tries and for losing by 7 or less, 3 more for a Grand Slam.":("Points : 4 pour une victoire, 2 pour un nul, un bonus pour 4 essais et pour une défaite de 7 points ou moins, 3 de plus pour un Grand Chelem.","Punti: 4 per una vittoria, 2 per un pareggio, un bonus per 4 mete e per una sconfitta di 7 o meno, 3 in più per un Grande Slam.","Puntos: 4 por victoria, 2 por empate, un bonus por 4 ensayos y por perder por 7 o menos, 3 más por un Grand Slam."),
}
HEAD=[
 (r"The (\d{4}) Tri Nations as it was played, each pair three times: ",("Le Tri-Nations {y} tel qu'il s'est joué, chaque paire trois fois : ","Il Tri Nations {y} come fu giocato, ogni coppia tre volte: ","El Tri Naciones {y} tal como se jugó, cada pareja tres veces: ")),
 (r"The (\d{4}) Tri Nations as it was played, home and away \(shortened, World Cup year\): ",("Le Tri-Nations {y} tel qu'il s'est joué, en aller-retour (raccourci, année de Coupe du monde) : ","Il Tri Nations {y} come fu giocato, andata e ritorno (ridotto, anno del Mondiale): ","El Tri Naciones {y} tal como se jugó, ida y vuelta (reducido, año de Mundial): ")),
 (r"The (\d{4}) championship as it was played: ",("Le Tournoi {y} tel qu'il s'est joué : ","Il torneo {y} come fu giocato: ","El torneo {y} tal como se jugó: ")),
 (r"The (\d{4}) Rugby Championship as it was played: ",("Le Rugby Championship {y} tel qu'il s'est joué : ","Il Rugby Championship {y} come fu giocato: ","El Rugby Championship {y} tal como se jugó: ")),
 (r"The (\d{4}) Rugby Championship as it was played \(single round, World Cup year\): ",("Le Rugby Championship {y} tel qu'il s'est joué (matchs simples, année de Coupe du monde) : ","Il Rugby Championship {y} come fu giocato (girone unico, anno del Mondiale): ","El Rugby Championship {y} tal como se jugó (una sola vuelta, año de Mundial): ")),
 (r"The (\d{4}) Rugby Championship \(played as the Tri Nations\) as it was played \(all in Australia, South Africa withdrew\): ",("Le Rugby Championship {y} (joué comme Tri-Nations) tel qu'il s'est joué (tout en Australie, l'Afrique du Sud s'étant retirée) : ","Il Rugby Championship {y} (giocato come Tri Nations) come fu giocato (tutto in Australia, il Sudafrica si ritirò): ","El Rugby Championship {y} (jugado como Tri Naciones) tal como se jugó (todo en Australia, Sudáfrica se retiró): ")),
]
MID="the real fixtures, dates and grounds, with each nation's season (\\d{4}) squad \\(or the nearest one in the data\\)\\. "
out=[]
for i,k in enumerate(keys):
    for h,tr in HEAD:
        m=re.fullmatch(h+MID+"(Points: .*)",k)
        if m:
            y=m.group(1); tail=TAIL[m.group(3)]
            parts=[tr[j].format(y=y)+[SQ_FR,SQ_IT,SQ_ES][j].format(y=m.group(2))+" "+tail[j] for j in range(3)]
            out.append(f"{i}¦"+"¦".join(parts))
open('tr/zz_gen.txt','w').write("\n".join(out)+"\n")
print(len(out))
