# Ubicar corte: el programa elige solo de dónde sale el cliente

Jan approved this design on 2026-12-28.

## Intent

When the cut is located, the program used to show a menu whenever the client was in more than one place in the scheme. The person then had to choose the mufa the client comes out of.

Now the program chooses on its own, following the same reasoning the technician uses. It asks only when there is real doubt. The aim is that the crew is never sent down the wrong branch when a client has several sites or appears in several zones.

## The rules, in order (Jan's)

1. **ID.** The ID is unique. If it is known, the place in the scheme whose «ID de servicio» matches is used, with no question.
   - The ID can be typed in the box (`ID496240`).
   - With a coordinate, the ID comes from the description of the nearest KMZ client line (`…<br>ID496240<br>…`).
2. **Zone, from the coordinate.** Only the places in zones that have a mufa near the coordinate count. If the client is in Jinotega, only Jinotega's places are offered.
3. **Nearest mufa.** Among the places that are left, the one whose mufa is closest to the client's coordinate wins.
4. **Same mufa.** If two places are at the same mufa, the KMZ decides. The nearest client line gives an ID and a name; the place whose ID, or else whose name, matches it wins.
5. **Real doubt.** If there is still a tie, the program shows the options, already filtered.

## Calls of mine (Jan can correct them)

- **Zone near the coordinate:** a project with one of its mufas within 3 km of the coordinate. If no zone is that close, no place is discarded.
- **Clear win at rule 3:** the second-nearest mufa is at least 40 m farther and at least 1.3 times as far as the first. If it is not, the tie goes on to rule 4 (the KMZ line) and then to the options.
- **Code typed alone (no coordinate):** the saved coordinate of the client (COORDENADA CLIENTES) is used as the coordinate. If it has several coordinates and those do not settle the place, the program asks.
- **Names:** they are compared normalized, without accents, case or punctuation. «Optica Central Plaz Tonalli» and «Optica Central S.A» are told apart by their words.
- **The result says how the place was chosen**, for example «Elegido por ID496240», «Elegido por la zona y la mufa más cercana: MUFA BANCO FOMENTO a 80 m» or «Elegido por el KMZ: …». When the person picked it from the options, it says so too.
- **Saved cuts keep that note.**

## Approaches

- **(chosen) A step that orders the places, in `ubicar`.** Before the menu, the places are filtered and scored. The menu stays only for real doubt. Everything else (route, walk, capture) is unchanged.
- **(rejected) Storing a fixed client → place link.** That is the same kind of saved link Jan already asked to remove for the KMZ. It goes stale as soon as the scheme changes.

## Not in scope

- Changing how the route is walked or drawn.
- The cut marker on the visor map.
