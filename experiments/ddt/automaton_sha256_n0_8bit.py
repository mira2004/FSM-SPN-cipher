import re
import hashlib

# The transition table of the permutation automaton is embedded in the code.
# Rows: states 00..FF.
# Columns: input symbols 00..0F.
AUTOMATON_TEXT = r"""
 S  | 00 | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 0A | 0B | 0C | 0D | 0E | 0F |
+------------------------------------------------------------------------------------+
| 00 | A3 | 72 | 18 | 79 | 1F | A0 | 5A | 22 | EB | FB | E7 | 3D | 2B | 3E | 35 | DA |
| 01 | 10 | DF | C2 | ED | FC | 7A | AB | 32 | 08 | F9 | 40 | 03 | 08 | 06 | 37 | 35 |
| 02 | 42 | 39 | AC | 51 | 40 | 14 | 72 | 39 | BB | 98 | 30 | EF | AA | 3B | 42 | B3 |
| 03 | 1D | FF | C0 | B6 | 75 | 78 | 6A | CF | 8B | 46 | 82 | 5E | D5 | 38 | 90 | 94 |
| 04 | 6B | 4A | 9B | 0F | B0 | 23 | 9E | BC | 62 | 28 | 08 | 99 | EB | A5 | F8 | 6E |
| 05 | 36 | F6 | 50 | 3C | C6 | E8 | 4A | 86 | CB | 6F | 3B | E3 | 61 | C3 | A9 | 1F |
| 06 | FC | B4 | 74 | 9E | 2A | CC | 42 | D4 | DB | 25 | 55 | 8C | 54 | 3D | E7 | FD |
| 07 | 8E | F5 | 60 | CB | C5 | D8 | EA | EA | 8A | E2 | 00 | DC | 8B | 97 | C6 | 86 |
| 08 | C7 | 6E | D9 | 20 | C8 | 61 | E8 | 7E | 8E | 70 | 14 | 6F | 5B | EA | D3 | 1E |
| 09 | 47 | F0 | 30 | 17 | 9D | 88 | AA | 78 | 0A | B0 | 45 | 9D | B4 | 59 | 9B | 11 |
| 0A | 69 | 30 | 3C | DB | F3 | 84 | 52 | 70 | FB | B1 | 89 | 52 | 1E | C0 | 7B | 38 |
| 0B | 5F | CA | 93 | 16 | 7C | 2B | 2F | 3E | 01 | 78 | DD | EC | C0 | 2C | 71 | FA |
| 0C | 34 | 8C | F7 | E8 | 85 | 4F | 86 | 4A | 52 | F6 | BA | 28 | 94 | A6 | 2A | 49 |
| 0D | A4 | C1 | 23 | 10 | CA | 9B | FE | 67 | A2 | 53 | 8E | 84 | A2 | 13 | D0 | 19 |
| 0E | 35 | B1 | 24 | 42 | 72 | 9C | 02 | 46 | 5B | 77 | 10 | CD | 6B | F3 | BA | 6A |
| 0F | 2F | F1 | 20 | F9 | 9C | 98 | 35 | 5C | 35 | 34 | AB | 77 | 0D | 84 | 41 | 66 |
| 10 | A9 | E1 | 21 | D5 | 5A | 99 | D3 | 1F | F8 | 5C | 1E | D9 | 13 | 54 | 30 | 26 |
| 11 | 08 | E5 | 61 | BA | 55 | D9 | 80 | F7 | 5E | 41 | 24 | 72 | D6 | 46 | 19 | 5A |
| 12 | D1 | 33 | 0C | 2C | F0 | B4 | F2 | 1C | BA | 3C | B2 | 6D | F4 | 94 | 14 | A1 |
| 13 | 93 | 06 | 5F | 45 | 80 | E7 | 94 | 7A | 76 | F0 | DB | DF | 58 | B9 | B9 | 06 |
| 14 | FE | CE | D3 | 4A | 69 | 6B | 8E | 18 | 42 | BC | D4 | 47 | A1 | 58 | 64 | AB |
| 15 | AC | 28 | BD | F2 | 7B | 05 | BC | 61 | 26 | 93 | C6 | AB | A6 | B0 | 74 | BB |
| 16 | DD | 2E | DD | CE | AE | 65 | 30 | 3F | 3F | 58 | FA | D5 | CE | 37 | 17 | 54 |
| 17 | 71 | 0A | 9F | 5E | 98 | 27 | 59 | FC | ED | 20 | 3F | 23 | B3 | DA | 32 | 9B |
| 18 | 50 | 90 | 36 | B1 | 52 | 8E | 34 | 16 | 37 | 7D | 49 | 7A | E4 | 72 | CC | 8D |
| 19 | CC | C0 | 33 | E9 | E4 | 8B | B8 | 48 | 2E | B6 | 22 | 6E | B5 | D3 | 83 | 47 |
| 1A | 20 | AB | 85 | AF | 5B | 3D | 08 | 80 | 4F | AF | 57 | E1 | FF | B1 | C7 | 3B |
| 1B | FF | F3 | 00 | E0 | 9E | B8 | 0A | 14 | 4B | 3D | 7E | A2 | 5E | 0D | F4 | 88 |
| 1C | D0 | 0E | DF | 86 | 07 | 67 | 76 | 10 | B3 | BD | 18 | 88 | 0B | C1 | 84 | 82 |
| 1D | F7 | 1A | 9E | 5C | 3E | 26 | 16 | CB | 73 | C6 | 0E | 8D | 8D | 30 | 09 | 2E |
| 1E | E5 | B3 | 04 | 5B | 70 | BC | 3D | 0E | 25 | 7E | C5 | 18 | 38 | 7A | 0F | 84 |
| 1F | 4D | 63 | 09 | C1 | 31 | B1 | D2 | 55 | FA | 15 | F5 | 79 | 2D | D6 | 86 | 67 |
| 20 | 9E | 26 | 5D | 2F | 13 | E5 | 4E | AF | C3 | 4A | 1B | 82 | 27 | 0B | B7 | 3A |
| 21 | 06 | 82 | 17 | 11 | 05 | AF | DD | F0 | E4 | A1 | 16 | 01 | 29 | 66 | 00 | B1 |
| 22 | 4E | 24 | 7D | 98 | 3A | C5 | E7 | DB | 90 | C4 | 06 | 57 | C5 | 02 | 23 | 04 |
| 23 | 92 | 3B | 8C | 59 | CF | 34 | 0D | E3 | 45 | C3 | F4 | 3A | A5 | 90 | 79 | 93 |
| 24 | A2 | 4F | CB | D3 | E8 | 73 | DE | 2E | E2 | 7A | 4D | D8 | D4 | 6B | A5 | F9 |
| 25 | CE | BA | 94 | 3E | 65 | 2C | 36 | 82 | 33 | EF | 0A | A5 | 8F | 29 | E2 | 8E |
| 26 | 83 | D5 | 62 | 05 | 7E | DA | ED | 1D | 84 | 1C | FD | 81 | 82 | E4 | 73 | B4 |
| 27 | BF | BC | F4 | 26 | 00 | 4C | 01 | 98 | 5D | AC | 47 | DB | B6 | D5 | 21 | 62 |
| 28 | 0D | 2C | FD | 82 | 24 | 45 | E0 | 2C | 9E | 3A | 7A | 00 | 6E | 14 | 9D | FC |
| 29 | E4 | 8E | D7 | F4 | 10 | 6F | B5 | 79 | 34 | 90 | 95 | FD | AD | 8F | 06 | CA |
| 2A | 24 | 5F | CA | DE | 83 | 72 | 29 | 83 | 0D | CF | 73 | 76 | FD | 60 | 95 | F4 |
| 2B | 86 | 1C | FE | F6 | 82 | 46 | FB | 04 | A8 | 3F | A4 | F3 | 41 | 65 | FC | 45 |
| 2C | 9C | 5C | FA | A2 | C7 | 42 | BF | BF | 20 | 48 | 69 | 49 | D9 | BA | 52 | 9D |
| 2D | 97 | F2 | 10 | 0E | 9F | A8 | 95 | 30 | 74 | B9 | 90 | 48 | E7 | D0 | 2E | FF |
| 2E | F2 | D3 | 02 | 88 | DC | BA | 0B | 5E | 49 | 74 | 8F | FF | 67 | 55 | C0 | 7A |
| 2F | 68 | 0D | EF | 3F | 6F | 57 | 3A | F9 | 2B | 80 | 92 | B7 | 3E | 5C | 7A | 15 |
| 30 | 5A | 03 | 0F | 1D | 17 | B7 | BD | 2B | 24 | DA | B0 | 9E | DC | 18 | C9 | 71 |
| 31 | B7 | 55 | 6A | 9A | A0 | D2 | 1D | 47 | 65 | 57 | 37 | F4 | 65 | E8 | DC | C4 |
| 32 | 14 | 2B | 8D | 53 | E2 | 35 | 2B | 17 | 09 | 5D | 01 | 94 | 64 | D1 | 18 | 14 |
| 33 | 15 | 16 | 5E | 38 | 12 | E6 | 8C | 8C | 46 | 2E | 59 | 71 | 60 | 16 | 8A | 4E |
| 34 | 62 | 9E | D6 | 70 | 93 | 6E | 73 | 73 | B9 | D1 | BB | 53 | 51 | E0 | 3A | 2A |
| 35 | 4C | 5E | DA | 92 | 95 | 62 | 7F | 08 | A1 | BE | F3 | 9C | E5 | 43 | EA | 85 |
| 36 | 8D | B2 | 14 | B5 | 71 | AC | A2 | 2A | 1A | FA | 2B | F2 | 81 | A7 | D5 | F3 |
| 37 | 74 | C3 | 03 | 75 | CB | BB | 79 | B5 | AD | 09 | 41 | 51 | BE | 40 | 56 | 3F |
| 38 | 22 | D1 | 22 | E4 | BD | 9A | 9C | 28 | 66 | BA | 1C | 2A | 3B | D8 | ED | F6 |
| 39 | ED | 5A | 9A | 64 | 62 | 22 | A4 | 97 | 16 | 4D | 50 | 37 | 43 | 62 | 6C | 1A |
| 3A | 89 | 46 | 5B | EB | 8F | E3 | 7C | D6 | A7 | 65 | 13 | 65 | 68 | 39 | 2B | A0 |
| 3B | A6 | BB | 84 | 85 | 29 | 3C | D6 | 7C | F2 | 30 | B1 | 4F | 8A | 5E | B8 | 7D |
| 3C | B8 | 0F | CF | 68 | 06 | 77 | E9 | 34 | 8C | 39 | F6 | 62 | B2 | 1C | 5E | F5 |
| 3D | C5 | 14 | 7E | F1 | 0D | C6 | 58 | B6 | EF | 69 | 6F | A4 | 7A | 2F | BC | A6 |
| 3E | EC | 67 | 49 | 25 | A6 | F1 | CE | 8A | C2 | EE | EE | D2 | 28 | 4A | 9A | 9A |
| 3F | 59 | 44 | 7B | 00 | 08 | C3 | 67 | FE | 91 | 60 | 07 | B0 | AF | 44 | F5 | EE |
| 40 | 3D | 58 | BA | 52 | B7 | 02 | 50 | E4 | FF | 23 | 99 | E2 | 3D | A4 | 02 | 34 |
| 41 | 0A | 9F | C6 | 12 | ED | 7E | D1 | 8B | FC | CE | BF | B9 | 57 | F9 | 75 | DD |
| 42 | 49 | 97 | 46 | 4D | BC | FE | 49 | 58 | CD | B4 | 1F | EE | 2A | 12 | AF | F1 |
| 43 | C1 | E0 | 31 | 21 | 35 | 89 | CA | A3 | CA | CB | 8C | 33 | E6 | 9F | 62 | 4A |
| 44 | 55 | 59 | AA | 89 | 23 | 12 | 54 | CD | F7 | 06 | 17 | 08 | 5C | 20 | 48 | 2B |
| 45 | B0 | E6 | 51 | 36 | 1D | E9 | 4F | E5 | C1 | 03 | CE | 4D | D8 | 82 | 6A | D9 |
| 46 | 03 | 4B | 8B | 0B | 77 | 33 | F1 | C2 | BC | E7 | 6A | 73 | 6C | 70 | 13 | E0 |
| 47 | 81 | AF | C5 | FE | 11 | 7D | C4 | 4C | D6 | 36 | 60 | 4A | 04 | CE | 16 | E5 |
| 48 | 23 | EC | F1 | 4E | 4A | 49 | 18 | 24 | 6F | 3B | B6 | CF | C4 | 8D | 7D | D5 |
| 49 | 4B | ED | E1 | 9C | 9B | 59 | C2 | F1 | DA | 81 | 64 | 25 | DA | D7 | E0 | C8 |
| 4A | 2D | 8B | 87 | B8 | 8C | 3F | 6C | 72 | 87 | F1 | 15 | BC | 69 | AC | A8 | F0 |
| 4B | 66 | 6A | 99 | 8D | 34 | 21 | 6F | AC | 81 | 2A | 75 | C4 | EC | F5 | FD | 65 |
| 4C | 8B | 3C | FC | 47 | AF | 44 | 51 | AE | FD | 6A | EA | AE | EF | 53 | 60 | 73 |
| 4D | A0 | 35 | 6C | 2D | F2 | D4 | 41 | 0A | DD | FE | 2A | 13 | AB | E1 | B1 | AC |
| 4E | 95 | 88 | B7 | B4 | 90 | 0F | 27 | 6C | 11 | 32 | B3 | 83 | F5 | D2 | 3F | 18 |
| 4F | 5C | 8D | E7 | 49 | 25 | 5F | 17 | 81 | 71 | 8F | 7D | C2 | 19 | C7 | FA | 9F |
| 50 | F4 | 5D | EA | E6 | 2C | 52 | 07 | 25 | 51 | 1B | 2D | A3 | 99 | 32 | 61 | 57 |
| 51 | 3E | 1F | CE | E3 | A4 | 76 | 74 | 84 | B7 | 2F | D7 | CC | 03 | 92 | FE | 46 |
| 52 | 38 | 91 | 26 | BF | 36 | 9E | 7D | 9C | A5 | 2C | DE | 90 | 78 | E6 | DA | D2 |
| 53 | AF | 6F | C9 | 9B | 41 | 71 | 98 | 01 | 6E | 9F | AF | 85 | 11 | 9D | 36 | 2F |
| 54 | 58 | 79 | A8 | AA | FF | 10 | E3 | F2 | 98 | E1 | AD | 55 | 50 | 11 | 65 | CD |
| 55 | 1E | B8 | B4 | B9 | D0 | 0C | 77 | 5A | B1 | F4 | 8D | 70 | 12 | D9 | 04 | BD |
| 56 | 31 | 45 | 6B | DC | 7F | D3 | 8A | 31 | 4A | 99 | 42 | 5A | 0E | 8A | D1 | 8B |
| 57 | C2 | A7 | 45 | A3 | 48 | FD | 4C | 3B | C7 | D8 | F1 | 1D | CA | CF | 27 | 0D |
| 58 | 04 | F8 | B0 | 94 | 73 | 08 | 78 | FF | AF | 40 | A0 | CA | 42 | 7C | F0 | 79 |
| 59 | EE | 1D | EE | 7D | 53 | 56 | DB | 4D | E8 | 16 | 85 | 19 | A7 | EB | EB | 92 |
| 5A | B9 | 32 | 1C | C2 | F1 | A4 | 6D | 38 | 85 | B8 | 5C | 87 | 4D | 49 | CE | D6 |
| 5B | 4F | 19 | AE | CD | 9A | 16 | 05 | B1 | 55 | 89 | 53 | B2 | 75 | A8 | 07 | BC |
| 5C | 33 | 3F | CC | 81 | 50 | 74 | 22 | 0F | 1B | 5E | D3 | 91 | 1D | 8B | CF | 8A |
| 5D | A1 | 08 | BF | 72 | F5 | 07 | B4 | 33 | 36 | D9 | 8A | F6 | 9C | 0A | 96 | 81 |
| 5E | 7E | 50 | 3A | 5A | 89 | 82 | BA | DC | 2A | 24 | 5D | B5 | B1 | 0F | E4 | 3D |
| 5F | 29 | 7F | C8 | DF | AD | 70 | D9 | D9 | EC | 84 | EB | 2B | 71 | 15 | 24 | EF |
| 60 | 67 | 57 | 4A | 4B | 1B | F2 | A9 | A6 | 0C | 6B | 4C | 21 | D0 | 2D | 4B | 91 |
| 61 | C9 | 09 | AF | CA | A9 | 17 | 33 | E1 | 39 | 83 | 98 | 1C | 2C | E2 | 98 | 76 |
| 62 | 91 | 7C | F8 | EA | 6E | 40 | F9 | 90 | AC | AD | 8B | 14 | 1C | 4C | C1 | 4B |
| 63 | C0 | DD | E2 | E2 | 22 | 5A | D8 | 93 | EE | CD | 4F | D6 | 35 | E7 | D9 | E8 |
| 64 | 78 | DE | D2 | 6C | 4F | 6A | 32 | AB | 3B | CA | 94 | E9 | 8C | C9 | A3 | 23 |
| 65 | 63 | A3 | 05 | DA | 64 | BD | F7 | 7F | B0 | 50 | 11 | B6 | AE | B5 | AA | 09 |
| 66 | F8 | 40 | 3B | D9 | 37 | 83 | 31 | 75 | 3D | 11 | B8 | 1B | 8E | 2A | 9C | 90 |
| 67 | D2 | 74 | 78 | E1 | DA | C0 | 68 | 5B | 8F | D4 | E6 | 43 | 56 | 78 | 1C | 39 |
| 68 | 43 | 04 | 7F | 9F | 59 | C7 | 1E | 99 | 63 | 8C | CD | 0A | 06 | 48 | C4 | 3C |
| 69 | 87 | 21 | 2D | B3 | DE | 95 | 0C | A9 | 47 | 8A | 78 | 16 | 40 | 98 | 39 | B2 |
| 6A | 6C | F9 | A0 | EE | F4 | 18 | C8 | 37 | CE | 59 | E9 | 20 | 4C | 99 | AC | EB |
| 6B | 37 | CB | 83 | 14 | BE | 3B | F6 | 35 | B2 | 19 | EC | 06 | 7F | C6 | B0 | 17 |
| 6C | 8C | 8F | C7 | 1F | 86 | 7F | 26 | 26 | 13 | 7B | 81 | 17 | 7E | F2 | 45 | D0 |
| 6D | 99 | 95 | 66 | C7 | EC | DE | 20 | 9B | 1F | CC | A6 | 3B | 73 | E9 | 6E | B9 |
| 6E | 48 | AA | 95 | 7F | DB | 2D | 1B | FA | 69 | E0 | B4 | 0B | E1 | 01 | F2 | B6 |
| 6F | 57 | 23 | 0D | BB | 02 | B5 | 7E | 42 | A3 | F7 | BC | C3 | A8 | 33 | 87 | 02 |
| 70 | 5B | 3E | DC | B7 | E0 | 64 | 39 | 27 | 2D | 5B | 1A | 7B | 23 | 4D | 59 | 52 |
| 71 | CA | 4E | DB | 07 | FB | 63 | 85 | 94 | 54 | 2D | CC | 32 | C7 | 0E | 54 | 60 |
| 72 | BC | FB | 80 | 95 | A1 | 38 | F5 | EB | B4 | C2 | 38 | F5 | 0F | 09 | 99 | BA |
| 73 | B4 | 12 | 1E | F5 | 5E | A6 | 09 | CA | 4D | E6 | 0D | DA | 87 | FA | 25 | 69 |
| 74 | B6 | 68 | B9 | 30 | 57 | 01 | 99 | 4B | 6C | D6 | 9D | 11 | 9A | BD | 4C | E7 |
| 75 | E3 | 3D | EC | 2E | 26 | 54 | 3C | 44 | 27 | 37 | 83 | 44 | EE | 7E | 10 | 10 |
| 76 | 19 | 0B | 8F | 65 | 04 | 37 | CC | 1E | C6 | 7C | C8 | C9 | FB | 17 | F3 | 97 |
| 77 | 60 | E4 | 71 | 54 | 54 | C9 | 1F | D3 | 61 | C5 | CA | 98 | 6F | 9B | C3 | 2D |
| 78 | 16 | 51 | 2A | 93 | 3D | 92 | 53 | 3A | F9 | F8 | 6B | 5F | F7 | 36 | F6 | D3 |
| 79 | 2E | CC | F3 | 87 | 84 | 4B | AE | 51 | 02 | 95 | 80 | 92 | E0 | B4 | 01 | 4C |
| 7A | 90 | 41 | 2B | 5F | B8 | 93 | 8B | 7B | 48 | D0 | A7 | F1 | 93 | AF | F1 | E4 |
| 7B | 61 | D9 | A2 | 02 | 1A | 1A | 60 | 09 | 9F | 9E | 36 | 7D | 49 | AE | DB | C1 |
| 7C | 3C | 65 | 69 | 35 | C3 | D1 | 10 | 76 | 7F | 71 | 67 | 07 | BA | 1D | 94 | 64 |
| 7D | 6F | BE | D4 | 40 | 5F | 6C | A5 | DD | 14 | 04 | 21 | 0E | F2 | 19 | 8D | 50 |
| 7E | DE | 69 | A9 | A7 | 94 | 11 | 14 | 5F | 77 | 54 | 93 | FB | 79 | 1A | 55 | C0 |
| 7F | D8 | E7 | 41 | 1A | 4C | F9 | 2D | AA | 05 | EA | 7B | A7 | 24 | 52 | DE | 00 |
| 80 | D4 | FA | 90 | 8E | E5 | 28 | 5F | 41 | E1 | 97 | DC | 1F | 20 | 6A | D8 | AD |
| 81 | 8A | 01 | 2F | 58 | 2E | 97 | 88 | A5 | 4E | 0B | 6C | 4B | D1 | E5 | 93 | 78 |
| 82 | 77 | 84 | 77 | CC | 66 | CF | 9F | F6 | 60 | 61 | CB | 7F | 05 | DD | 15 | C7 |
| 83 | F1 | 94 | 76 | 33 | 6C | CE | A0 | BE | 1E | 68 | 34 | D1 | 37 | 22 | 1B | D8 |
| 84 | D6 | 80 | 37 | 01 | 60 | 8F | 03 | 0C | 59 | 3E | 9F | D4 | BB | 31 | 0E | 4F |
| 85 | 0F | 56 | 5A | 3A | 58 | E2 | 57 | 13 | F1 | DD | 68 | CB | 0C | FC | 44 | 96 |
| 86 | AA | A6 | 55 | 37 | 0A | ED | 12 | E2 | 7B | E3 | 56 | F7 | DD | F7 | E8 | 0C |
| 87 | 18 | 36 | 5C | 6E | EB | E4 | 0F | 77 | 41 | 51 | A5 | 2C | 83 | 23 | 5D | 48 |
| 88 | E0 | 7A | 98 | 63 | 01 | 20 | 5D | D5 | E5 | 05 | 9B | 6A | 80 | 28 | 8B | 22 |
| 89 | 46 | CD | E3 | A5 | 79 | 5B | E5 | 4F | 94 | 56 | A2 | 78 | A3 | F0 | E6 | 8F |
| 8A | 12 | A5 | 65 | BC | 1E | DD | D0 | C1 | FE | 87 | 77 | C8 | D2 | 79 | EC | 5B |
| 8B | 27 | 18 | BE | 6F | A2 | 06 | 96 | EE | 72 | 62 | 3D | 58 | 72 | 56 | 82 | A8 |
| 8C | F3 | EE | D1 | 22 | 2B | 69 | 8F | 52 | 40 | F5 | 25 | 1A | 98 | 00 | 50 | 59 |
| 8D | CD | FD | E0 | 50 | E3 | 58 | B3 | C4 | 38 | 27 | A8 | 8B | 15 | 4E | 6F | 2C |
| 8E | B2 | 9C | F6 | D8 | B6 | 4E | 15 | 15 | 75 | 1D | 20 | 86 | BC | 5F | D2 | DB |
| 8F | 21 | 96 | 56 | F3 | 21 | EE | 04 | FB | 57 | C0 | 5E | 04 | CF | C5 | 2D | CE |
| 90 | DB | A0 | 35 | 80 | B5 | 8D | 7B | 21 | A9 | 9B | 4B | 89 | CC | FE | 11 | 5D |
| 91 | E1 | 47 | 4B | 43 | 1C | F3 | EC | 57 | 86 | 55 | 88 | 8F | 55 | 86 | BB | A3 |
| 92 | EF | 20 | 3D | 8B | 5D | 85 | C6 | D8 | D2 | A4 | 26 | FC | D3 | CA | DF | 4D |
| 93 | 7B | 99 | A6 | AC | 43 | 1E | 70 | AD | BF | 0A | FE | C7 | 90 | 2E | 4E | A7 |
| 94 | DC | 13 | 0E | FB | D6 | B6 | 91 | 19 | 7C | 9C | 9A | 30 | 0A | 6E | FB | 51 |
| 95 | 51 | AD | E5 | BE | 20 | 5D | 6B | 85 | 89 | 0F | 46 | 9F | 4F | 93 | 9E | 5F |
| 96 | 79 | E3 | 01 | 61 | 8A | B9 | C0 | 65 | DE | 13 | AA | 0C | C8 | C2 | 51 | 05 |
| 97 | 02 | 76 | 58 | AE | 4D | E0 | CD | 54 | C4 | 35 | CF | 96 | 84 | C4 | 88 | 7B |
| 98 | 8F | C8 | B3 | 66 | 47 | 0B | DF | 64 | E0 | 33 | 61 | 39 | 59 | 88 | 9F | 0E |
| 99 | E2 | 00 | 3F | 62 | D9 | 87 | 06 | 6F | 53 | 52 | 03 | A1 | E8 | 5D | 67 | 9C |
| 9A | 1A | 4C | FB | 31 | E9 | 43 | D7 | 36 | F0 | 79 | 05 | E7 | 7B | C8 | 77 | E1 |
| 9B | 2B | 05 | 6F | 97 | 45 | D7 | A1 | F4 | 1C | 21 | 09 | E0 | 5F | E3 | B5 | 43 |
| 9C | 80 | 92 | 16 | FD | D8 | AE | E4 | 05 | 96 | 1F | C9 | AF | 44 | 51 | 46 | 25 |
| 9D | 94 | B5 | 64 | A9 | 96 | DC | F8 | DA | AE | E4 | 04 | 66 | BF | 8E | 3C | 58 |
| 9E | 64 | 10 | 3E | 03 | AC | 86 | FC | F3 | A6 | C1 | AE | 0F | 32 | DB | A4 | E6 |
| 9F | B3 | A1 | 25 | F7 | F7 | 9D | 87 | 00 | 50 | BF | 3C | 63 | 97 | 10 | 72 | 63 |
| A0 | 30 | 78 | B8 | D4 | 28 | 00 | F4 | A1 | B6 | 8B | 86 | BF | 62 | 21 | 1F | 1C |
| A1 | CF | 87 | 47 | 71 | 15 | FF | 55 | 87 | F5 | 4F | 23 | 40 | 10 | 95 | 66 | 56 |
| A2 | 6D | C4 | 73 | 34 | C2 | CB | 4D | 71 | C5 | 91 | FF | C5 | 2F | 68 | A6 | 0A |
| A3 | 85 | 5B | 8A | AB | B9 | 32 | 82 | 63 | 5A | D3 | 35 | DD | 36 | 64 | 0A | 41 |
| A4 | 6E | 83 | 07 | 78 | 8B | BF | 19 | 6E | 6D | 72 | 7F | EB | 92 | 4B | B4 | 40 |
| A5 | 82 | E8 | B1 | 4C | C0 | 09 | 24 | B2 | 17 | E9 | 87 | 64 | 21 | 67 | CA | 20 |
| A6 | 9D | 61 | 29 | 08 | 30 | 91 | 3B | B3 | 29 | C9 | C3 | AC | 26 | EF | C2 | BE |
| A7 | 9F | 1B | 8E | F8 | D4 | 36 | C5 | 06 | D4 | 7F | 33 | 67 | DF | F1 | 6B | 83 |
| A8 | 5E | F7 | 40 | 90 | C1 | F8 | 56 | 59 | F3 | 94 | C2 | 09 | 96 | A9 | 1D | CF |
| A9 | 73 | 70 | 38 | B2 | 5C | 80 | D4 | E8 | F6 | A2 | E0 | E8 | 00 | ED | 76 | 6F |
| AA | 45 | 8A | 97 | 19 | F8 | 2F | 1C | 0D | 67 | 1E | D2 | 56 | B7 | CD | AD | F7 |
| AB | F6 | 27 | 4D | D1 | 78 | F5 | B1 | 50 | 3C | B5 | 7C | 68 | 9D | 81 | B3 | D1 |
| AC | EA | E9 | A1 | C9 | 2F | 19 | E2 | B8 | 9A | A8 | 31 | 8E | A9 | 7D | 47 | 72 |
| AD | DA | 9D | E6 | 6B | 38 | 5E | A7 | 49 | 10 | 96 | 5F | 6C | 22 | 83 | EF | 08 |
| AE | 13 | 98 | B6 | 76 | B4 | 0E | 81 | BD | 5C | 08 | E8 | 2D | DB | DF | 4A | AF |
| AF | 1C | C2 | 13 | E7 | C9 | AB | 5E | 0B | E3 | DE | B5 | BB | 48 | 47 | BF | 80 |
| B0 | 70 | 37 | 4C | 8F | 87 | F4 | 9B | DF | 68 | 44 | 44 | C6 | 9F | 1F | D7 | 0B |
| B1 | DF | 54 | 7A | 84 | 14 | C2 | B9 | 02 | 2C | FF | 29 | 1E | 4A | 2B | 5B | 6D |
| B2 | 05 | C5 | 63 | 7B | 97 | DB | 9A | 95 | 6A | 0D | D6 | 2F | 6D | D4 | 2C | FE |
| B3 | 7F | 6D | E9 | CF | 27 | 51 | 7A | 6B | AB | D2 | 62 | 50 | F6 | 42 | 6D | A5 |
| B4 | 96 | CF | C3 | A4 | 68 | 7B | 11 | 3C | 7D | 38 | 3A | AD | 18 | 85 | BE | DC |
| B5 | 3B | D6 | 52 | 41 | FE | EA | 1A | B0 | 6B | A9 | B9 | BE | 47 | 6C | 4D | 99 |
| B6 | D5 | C7 | 43 | 23 | DD | FB | 25 | F8 | 15 | A0 | BD | FA | 14 | 75 | 5A | E9 |
| B7 | B5 | 2F | CD | 13 | B1 | 75 | 13 | A8 | 79 | AA | 27 | 3F | FC | 8C | 58 | FB |
| B8 | D3 | 49 | AB | 67 | 16 | 13 | 66 | B4 | 93 | 29 | F9 | A6 | 30 | FD | 3E | 6C |
| B9 | AB | 9B | 86 | EC | 49 | 3E | EF | 89 | 80 | 8E | D8 | 12 | 3A | 73 | 0C | B0 |
| BA | 9A | D2 | 12 | FC | C4 | AA | FD | B9 | A4 | 88 | 51 | 15 | F0 | 24 | 92 | 77 |
| BB | 40 | 43 | 0B | C0 | 6B | B3 | 97 | A4 | 70 | 2B | 6D | 24 | ED | A3 | 31 | 16 |
| BC | 75 | FE | D0 | 8A | FA | 68 | FA | 4E | AA | 76 | BE | B4 | 66 | BF | DD | 29 |
| BD | 00 | 0C | FF | 1E | 4B | 47 | 3E | D0 | 23 | A5 | 19 | 5D | 07 | 87 | 12 | 75 |
| BE | E6 | F4 | 70 | 48 | 46 | C8 | 4B | CC | C9 | 26 | E5 | 36 | 16 | B2 | BD | DE |
| BF | 32 | 02 | 1F | FA | 03 | A7 | 63 | D7 | 99 | 45 | 02 | 74 | C1 | 1B | 68 | 31 |
| C0 | F9 | 7D | E8 | 60 | B3 | 50 | A3 | 60 | 18 | B3 | 32 | FE | C6 | B7 | 7C | 7F |
| C1 | 88 | 7B | 88 | 4F | AA | 30 | C7 | 92 | D0 | ED | 2E | 80 | F1 | F8 | C8 | 53 |
| C2 | AE | 52 | 1A | A0 | EA | A2 | EE | C3 | 82 | C7 | 58 | 60 | B8 | 50 | E3 | 8C |
| C3 | C4 | 29 | AD | 1C | 7A | 15 | 23 | 45 | 19 | 17 | 28 | 41 | 1F | 6D | AE | CC |
| C4 | BA | 75 | 68 | D2 | 09 | D0 | 5B | 68 | E9 | B2 | D5 | A9 | A0 | 1E | 4F | 12 |
| C5 | AD | 15 | 6E | 0D | 32 | D6 | D5 | A2 | F4 | EB | 39 | 4E | 70 | 4F | 5C | 55 |
| C6 | 2A | 38 | BC | D6 | 81 | 04 | CB | E9 | C8 | 82 | B7 | 05 | 34 | CB | 43 | C3 |
| C7 | 6A | 77 | 48 | 32 | 42 | F0 | CF | C0 | C0 | A7 | AC | 7C | 3C | 57 | 29 | ED |
| C8 | 76 | B9 | A4 | 91 | 99 | 1C | 6E | E6 | 83 | 63 | 5A | 9A | F8 | DC | 08 | B8 |
| C9 | BD | C6 | 53 | 04 | D1 | EB | B0 | 1A | 3E | FC | 65 | 10 | 2E | 91 | 70 | 30 |
| CA | C3 | 9A | 96 | A8 | 0C | 2E | 5C | 9F | E7 | 4C | 9C | F8 | E9 | FB | 8C | 33 |
| CB | 84 | 66 | 59 | 2B | B2 | E1 | 46 | FD | D3 | 00 | 79 | 38 | 1B | DE | D4 | 7E |
| CC | 0E | 6B | 89 | 29 | 0B | 31 | 3F | 9A | 21 | EC | 48 | 2E | F9 | 34 | E1 | 61 |
| CD | 0B | A2 | 15 | 3B | 0F | AD | 21 | D1 | 1D | 85 | F0 | 5C | FA | 89 | B2 | 98 |
| CE | 1B | 71 | 28 | 57 | FD | 90 | 93 | 8D | 78 | 0E | 63 | 02 | 95 | 04 | A1 | B5 |
| CF | 7D | 17 | 4E | FF | D5 | F6 | C9 | 7D | CC | 10 | F8 | 9B | 85 | BB | FF | 24 |
| D0 | EB | D4 | 72 | 0A | 92 | CA | A8 | EC | 0E | 22 | F2 | 6B | BD | 05 | CD | 37 |
| D1 | 09 | D8 | B2 | 96 | F6 | 0A | 61 | 43 | 9D | D7 | 91 | 97 | 25 | 96 | 8F | F2 |
| D2 | B1 | DB | 82 | 7E | 51 | 3A | 71 | E7 | BD | 43 | 2C | A8 | 9E | 74 | 33 | 70 |
| D3 | E8 | 93 | 06 | 73 | CE | BE | 45 | 23 | D5 | DB | 12 | 45 | 63 | 7F | 40 | 3E |
| D4 | 44 | B7 | 44 | D0 | 44 | FC | C3 | BB | D8 | C8 | E4 | B3 | 88 | F4 | F9 | 42 |
| D5 | CB | 73 | 08 | 46 | A7 | B0 | 2E | 74 | 03 | 31 | 72 | D7 | 76 | 26 | 1E | C2 |
| D6 | E9 | AE | D5 | AD | 61 | 6D | DC | BA | E6 | E8 | 66 | A0 | 01 | 5B | F7 | A2 |
| D7 | 5D | B0 | 34 | 09 | BB | 8C | AC | C5 | 06 | 07 | 5B | 27 | 4B | 9A | 49 | E3 |
| D8 | 0C | 11 | 2E | 28 | D3 | 96 | 64 | 20 | 97 | BB | D0 | E5 | 91 | 41 | 0D | DF |
| D9 | 7C | 2A | 9D | 2A | 39 | 25 | 2C | E0 | 07 | A3 | E1 | 7E | CB | AB | 0B | A9 |
| DA | BE | 81 | 27 | 44 | E6 | 9F | B7 | ED | 30 | 02 | 43 | 3E | 17 | CC | EE | 6B |
| DB | FB | 07 | 4F | 99 | 63 | F7 | B2 | 8E | 3A | 6E | 9E | 35 | 9B | 77 | 22 | D4 |
| DC | 56 | 1E | DE | 18 | 7D | 66 | 2A | 5D | 0B | 14 | 4A | 26 | 4E | B8 | A0 | EC |
| DD | 1F | 85 | 67 | 69 | F9 | DF | B6 | A7 | 32 | 4B | 6E | 95 | 89 | 69 | D6 | A4 |
| DE | D9 | DA | 92 | 7A | 91 | 2A | 48 | 12 | CF | FD | 4E | 42 | EA | A1 | 1A | 28 |
| DF | 3F | 22 | 1D | D7 | AB | A5 | 83 | 29 | 58 | 9A | 2F | 29 | 6A | BE | 53 | 1D |
| E0 | E7 | C9 | A3 | 7C | 4E | 1B | EB | A0 | 88 | AB | 1D | D3 | 3F | 9E | 03 | 9E |
| E1 | F5 | 60 | 39 | 1B | 8E | 81 | 44 | 69 | D7 | 92 | E3 | 46 | E2 | 27 | C5 | 36 |
| E2 | 17 | 6C | F9 | 24 | 6D | 41 | 65 | 6A | 95 | F2 | 76 | BA | 5D | 3F | 85 | 87 |
| E3 | F0 | A9 | A5 | 9D | 6A | 1D | A6 | 03 | 12 | DF | FC | 34 | 31 | A2 | E9 | AA |
| E4 | 2C | B6 | 54 | 6D | EE | EC | 8D | C6 | 44 | 67 | 0C | 59 | 39 | BC | 63 | EA |
| E5 | A5 | FC | F0 | A6 | CD | 48 | E6 | 91 | 92 | 8D | 0B | 61 | CD | 6F | 97 | 5C |
| E6 | 28 | 42 | 1B | 5D | BF | A3 | F3 | 56 | B8 | 75 | 96 | CE | 7D | 45 | 3D | 03 |
| E7 | 72 | 4D | EB | C3 | 8D | 53 | 00 | D2 | 5F | E5 | C4 | 0D | 46 | 3C | AB | 07 |
| E8 | 11 | E2 | 11 | DD | 3B | A9 | BB | 96 | 28 | 6D | DA | E6 | F3 | FF | 89 | 44 |
| E9 | A8 | DC | F2 | 83 | A3 | 4A | 9D | 62 | 64 | F3 | E2 | 3C | A4 | 61 | 26 | 74 |
| EA | BB | 48 | BB | B0 | 2D | 03 | 69 | 11 | 8D | 9D | D1 | 4C | C9 | 07 | A7 | BF |
| EB | 98 | A8 | B5 | 39 | EF | 0D | DA | 07 | EA | 5F | C1 | DE | B0 | 63 | 7F | E2 |
| EC | C6 | 53 | 0A | 77 | 3C | B2 | C1 | 2F | DC | 5A | 70 | 8A | 53 | AA | 20 | 7C |
| ED | D7 | BD | E4 | 15 | A8 | 5C | 90 | 53 | 7E | D5 | 74 | 31 | FE | B3 | 80 | F8 |
| EE | 7A | A4 | 75 | EF | BA | CD | 28 | C9 | 0F | 86 | 71 | 22 | 09 | EC | 38 | 21 |
| EF | 39 | AC | F5 | 55 | 67 | 4D | 92 | C7 | 7A | 47 | 52 | 75 | 86 | EE | 5F | 32 |
| F0 | 41 | 7E | D8 | 0C | 0E | 60 | 0E | 3D | 43 | 18 | A1 | C1 | 45 | 3A | A2 | 5E |
| F1 | 52 | EA | 91 | 56 | E7 | 29 | FF | 2D | A0 | 1A | FB | B1 | 5A | 71 | 8E | 27 |
| F2 | 65 | 2D | ED | 06 | D2 | 55 | F0 | 88 | BE | AE | 54 | EA | DE | 7B | 2F | 0F |
| F3 | 07 | BF | C4 | F0 | 76 | 7C | 40 | 40 | DF | B7 | F7 | E4 | 33 | 5A | 28 | AE |
| F4 | 3A | EB | 81 | 6A | CC | 39 | 62 | 9D | 9B | 0C | C7 | 5B | 77 | F6 | 57 | C5 |
| F5 | A7 | 86 | 57 | 27 | E1 | EF | 84 | DE | 56 | 64 | DF | AA | C2 | A0 | CB | 89 |
| F6 | FA | 3A | 9C | C4 | 33 | 24 | 47 | B7 | D1 | 49 | 0F | D0 | 1A | 76 | 34 | C9 |
| F7 | 9B | EF | C1 | C5 | 56 | 79 | 89 | EF | 4C | 42 | 97 | F0 | B9 | 03 | 91 | CB |
| F8 | 54 | 64 | 79 | 3D | DF | C1 | AF | 1B | 00 | DC | A3 | ED | E3 | B6 | E5 | 1B |
| F9 | 53 | D7 | 42 | 8C | 19 | FA | 37 | C8 | 31 | A6 | ED | 54 | 74 | 80 | 3B | 68 |
| FA | FD | 89 | A7 | E5 | 3F | 1F | 75 | CE | B5 | 66 | 84 | 69 | D7 | AD | 69 | 01 |
| FB | 01 | 31 | 2C | A1 | D7 | 94 | 38 | 6D | 2F | 12 | C0 | B8 | 7C | 25 | 78 | C6 |
| FC | 25 | 62 | 19 | 74 | 74 | A1 | AD | 8F | 04 | 4E | D9 | 93 | 02 | 35 | 05 | D7 |
| FD | 4A | D0 | 32 | BD | 88 | 8A | 43 | 9E | D9 | 6C | EF | C0 | 52 | 0C | 81 | 95 |
| FE | 26 | 25 | 6D | C8 | 18 | D5 | E1 | 66 | 9C | 73 | A9 | BD | AC | 08 | B6 | B7 |
| FF | C8 | 34 | 7C | C6 | A5 | C4 | BE | F5 | 22 | 01 | 3E | F9 | C3 | 9C | 7E | 13 |
+------------------------------------------------------------------------------------+

"""


def load_automaton_from_text(table_text: str) -> list[list[int]]:
    """
    Converts the text table of the automaton into a 256 x 16 matrix.
    table[state][input_symbol] = next_state
    """
    table = [[0] * 16 for _ in range(256)]
    loaded_states = set()

    for line in table_text.splitlines():
        parts = re.findall(r"\b[0-9A-Fa-f]{2}\b", line)

        # An automaton row has the form:
        # | state | 16 transition values |
        if len(parts) == 17:
            state = int(parts[0], 16)
            transitions = [int(x, 16) for x in parts[1:]]

            if not (0 <= state <= 255):
                raise ValueError(f"Invalid state: {state:02X}")

            table[state] = transitions
            loaded_states.add(state)

    if len(loaded_states) != 256:
        raise ValueError(f"{len(loaded_states)} states loaded instead of 256")

    return table


def high_nibble(byte_value: int) -> int:
    return (byte_value >> 4) & 0x0F


def low_nibble(byte_value: int) -> int:
    return byte_value & 0x0F


def split_byte_to_nibbles(byte_value: int) -> tuple[int, int]:
    return high_nibble(byte_value), low_nibble(byte_value)


def bit_msb(nibble: int, index: int) -> int:
    """index=0 is the most significant bit, index=3 is the least significant bit."""
    return (nibble >> (3 - index)) & 1


def bits_to_nibble_msb(bits: tuple[int, int, int, int]) -> int:
    b0, b1, b2, b3 = bits
    return ((b0 & 1) << 3) | ((b1 & 1) << 2) | ((b2 & 1) << 1) | (b3 & 1)


def compute_round_hash(key: bytes, round_number: int = 1) -> bytes:
    """
    Computes the hash used to select the initial control value of a round.

    Formula:
        H_r = SHA256(K_r || byte(r))

    where:
        K_r      is the round key;
        byte(r)  is the round number encoded as one byte.

    For the first round, K_r may be the original secret key.
    """
    if len(key) != 16:
        raise ValueError("The key must consist of 16 bytes")
    if not (0 <= round_number <= 255):
        raise ValueError("The round number must fit into one byte: 0..255")

    r_byte = round_number.to_bytes(1, byteorder="big")
    return hashlib.sha256(key + r_byte).digest()


def compute_n0(key: bytes, round_number: int = 1) -> int:
    """
    Computes the initial 8-bit control value n_0 of a round.

    Formula:
        H_r = SHA256(K_r || byte(r))
        n_0 = H_r mod 256

    Since mod 256 keeps the 8 least significant bits, n_0
    belongs to the set {0, 1, ..., 255}.

    This matters for the two transitions through the automaton:
        n_0 = n_H || n_L,
    where n_H is the high 4 bits and n_L is the low 4 bits.
    The byte first passes through the transition on n_H, and the intermediate
    state then passes through the transition on n_L.
    """
    digest = compute_round_hash(key, round_number)

    # H_r mod 256 is equivalent to taking the last byte of SHA-256.
    return digest[-1]



def compute_phi_raw(y_byte: int, key_byte: int) -> int:
    """
    Initial value of phi before the additional pass through the automaton.

        phi_raw_i = Y_i XOR K_i
    """
    return (y_byte ^ key_byte) & 0xFF


def automaton_two_pass(state: int, control_byte: int, automaton: list[list[int]]) -> tuple[int, int, int, int]:
    """
    Two transitions of the automaton driven by an 8-bit control value.

    control_byte consists of two nibbles:
        control_H = high 4 bits;
        control_L = low 4 bits.

    First, the transition on control_H is performed:
        state_1 = delta(state, control_H)

    Then the resulting state makes the transition on control_L:
        state_2 = delta(state_1, control_L)

    Returns control_H, state_1, control_L, state_2.
    """
    control_h = high_nibble(control_byte)
    control_l = low_nibble(control_byte)

    state_1 = automaton[state][control_h]
    state_2 = automaton[state_1][control_l]

    return control_h, state_1, control_l, state_2


def compute_next_n(
    y_byte: int,
    key_byte: int,
    n_i: int,
    automaton: list[list[int]],
) -> tuple[int, int, int, int, int]:
    """
    Computes the next control value.

    Logic:
        phi_raw_i = Y_i XOR K_i
        phi_1     = delta(phi_raw_i, n_H)
        phi_i     = delta(phi_1, n_L)
        n_{i+1}   = phi_i

    That is, the value Y_i XOR K_i passes through the automaton twice
    under the current control value n_i.
    """
    phi_raw = compute_phi_raw(y_byte, key_byte)
    phi_h, phi_first, phi_l, phi_i = automaton_two_pass(phi_raw, n_i, automaton)
    n_next = phi_i
    return phi_raw, phi_h, phi_first, phi_l, n_next


def compute_input_sequence(
    plaintext: bytes,
    key: bytes,
    automaton: list[list[int]],
    *,
    round_number: int = 1,
    verbose: bool = False,
    block_name: str = "Plaintext",
):
    """
    Generates the sequence of control values n_i and encrypts a 16-byte block.

    Initial value:
        H_r = SHA256(K_r || byte(r))
        n_0 = H_r mod 256

    For the i-th byte:
        1) take the current control value n_i;
        2) split it into two nibbles n_H and n_L;
        3) perform the two-transition substitution in the automaton:

              y_1 = delta(x_i, n_H)
              Y_i = delta(y_1, n_L)

        4) compute phi_i and pass it through the automaton twice under n_i:

              phi_i   = Y_i XOR K_i
              n_{i+1} = delta(delta(phi_i, n_H), n_L)

        5) n_{i+1} is the control value for the substitution of the next byte.

    Thus, each subsequent byte is substituted along a path
    that depends on the previous output byte Y_i and the corresponding key byte K_i.
    """
    if len(plaintext) != 16:
        raise ValueError("The plaintext must consist of 16 bytes")
    if len(key) != 16:
        raise ValueError("The key must consist of 16 bytes")

    n_values = []
    y_values = []
    traces = []

    n_i = compute_n0(key, round_number)

    if verbose:
        round_hash = compute_round_hash(key, round_number)
        print(f"\n=== Encryption of block {block_name}: r={round_number}, n0=SHA256(K_r||byte(r)) mod 256 ===")
        print(f"H_r = {round_hash.hex().upper()}")
        print(f"n0 = {n_i:02X}")
        print("phi_raw=Y_i XOR K_i, then phi_raw passes through the automaton under n_i")
        print(" i | PT | n_i | n_H| Xi | n_L| Y  | K  | phi| pH | p1 | pL | n_next")
        print("---+----+-----+----+----+----+----+----+----+----+----+----+-----------")

    for i, (pt_byte, key_byte) in enumerate(zip(plaintext, key)):
        n_h, y_first, n_l, y_byte = automaton_two_pass(pt_byte, n_i, automaton)
        phi_raw, phi_h, phi_first, phi_l, n_next = compute_next_n(
            y_byte,
            key_byte,
            n_i,
            automaton,
        )
        phi_i = n_next

        n_values.append(n_i)
        y_values.append(y_byte)

        traces.append({
            "i": i,
            "plaintext": pt_byte,
            "key": key_byte,
            "n_i": n_i,
            "n_h": n_h,
            "y_first": y_first,
            "n_l": n_l,
            "y": y_byte,
            "phi_raw": phi_raw,
            "phi_h": phi_h,
            "phi_first": phi_first,
            "phi_l": phi_l,
            "phi_i": phi_i,
            "n_next": n_next,
        })

        if verbose:
            print(
                f"{i:02d} | {pt_byte:02X} | {n_i:02X}  | {n_h:X}  | {y_first:02X} | "
                f"{n_l:X}  | {y_byte:02X} | {key_byte:02X} | {phi_raw:02X}  | "
                f"{phi_h:X}  | {phi_first:02X} | {phi_l:X}  |     {n_next:02X}"
            )

        n_i = n_next

    return n_values, y_values, traces


def encrypt_block(
    plaintext: bytes,
    key: bytes,
    automaton: list[list[int]],
    *,
    round_number: int = 1,
    verbose: bool = False,
    block_name: str = "Plaintext",
) -> bytes:
    """
    Encrypts a 16-byte block.

    For the first byte, n_0 = SHA256(K_r || byte(r)) mod 256 is used.
    For each subsequent byte:
        phi_raw_i = Y_i XOR K_i; phi_i = delta(delta(phi_raw_i, n_H), n_L); n_{i+1} = phi_i.
    """
    _, y_values, _ = compute_input_sequence(
        plaintext,
        key,
        automaton,
        round_number=round_number,
        verbose=verbose,
        block_name=block_name,
    )
    return bytes(y_values)


def build_inverse_automaton(automaton: list[list[int]]) -> list[list[int]]:
    """
    Builds the inverse transition table for each input symbol.

    Forward table:
        next_state = automaton[state][input_symbol]

    Inverse table:
        state = inverse[input_symbol][next_state]

    For correct decryption, each column of the automaton for a fixed
    input_symbol must be a permutation of the states 00..FF.
    """
    inverse = [[-1] * 256 for _ in range(16)]

    for input_symbol in range(16):
        for state in range(256):
            next_state = automaton[state][input_symbol]

            if inverse[input_symbol][next_state] != -1:
                prev = inverse[input_symbol][next_state]
                raise ValueError(
                    f"The automaton is not invertible for input {input_symbol:X}: "
                    f"state {next_state:02X} is reached from both {prev:02X} and {state:02X}"
                )

            inverse[input_symbol][next_state] = state

        missing = [s for s in range(256) if inverse[input_symbol][s] == -1]
        if missing:
            raise ValueError(
                f"The automaton is not a complete permutation for input {input_symbol:X}. "
                f"States without preimages: {missing[:10]}"
            )

    return inverse


def inverse_automaton_two_pass(
    y_byte: int,
    control_byte: int,
    inverse_automaton: list[list[int]],
) -> tuple[int, int, int, int]:
    """
    Inverse two transitions of the automaton.

    Encryption:
        y1 = delta(x, n_H)
        Y  = delta(y1, n_L)

    Decryption:
        y1 = delta^{-1}(Y, n_L)
        x  = delta^{-1}(y1, n_H)

    Returns:
        n_H, y1, n_L, x
    """
    control_h = high_nibble(control_byte)
    control_l = low_nibble(control_byte)

    y_first = inverse_automaton[control_l][y_byte]
    plaintext_byte = inverse_automaton[control_h][y_first]

    return control_h, y_first, control_l, plaintext_byte


def decrypt_block(
    ciphertext: bytes,
    key: bytes,
    automaton: list[list[int]],
    *,
    round_number: int = 1,
    verbose: bool = False,
    block_name: str = "Ciphertext",
) -> bytes:
    """
    Decrypts a 16-byte block.

    Note: during decryption, Y_i is already known,
    since Y_i = ciphertext[i]. Therefore phi_i and n_{i+1}
    are recovered uniquely:

        phi_i = Y_i XOR K_i
        n_{i+1} = phi_i
    """
    if len(ciphertext) != 16:
        raise ValueError("The ciphertext must consist of 16 bytes")
    if len(key) != 16:
        raise ValueError("The key must consist of 16 bytes")

    inverse_automaton = build_inverse_automaton(automaton)

    plaintext = []
    traces = []
    n_i = compute_n0(key, round_number)

    if verbose:
        round_hash = compute_round_hash(key, round_number)
        print(f"\n=== Decryption of block {block_name}: r={round_number}, n0=SHA256(K_r||byte(r)) mod 256 ===")
        print(f"H_r = {round_hash.hex().upper()}")
        print(f"n0 = {n_i:02X}")
        print("phi_raw=Y_i XOR K_i, then phi_raw passes through the automaton under n_i")
        print(" i | CT/Y | n_i | nH | y1 | nL | PT | K  | raw | pH | p1 | pL | phi/n_next")
        print("---+------+-----+----+----+----+----+----+-----+----+----+----+-----------")

    for i, (y_byte, key_byte) in enumerate(zip(ciphertext, key)):
        n_h, y_first, n_l, pt_byte = inverse_automaton_two_pass(
            y_byte,
            n_i,
            inverse_automaton,
        )

        phi_raw, phi_h, phi_first, phi_l, n_next = compute_next_n(
            y_byte,
            key_byte,
            n_i,
            automaton,
        )
        phi_i = n_next

        plaintext.append(pt_byte)

        traces.append({
            "i": i,
            "ciphertext": y_byte,
            "plaintext": pt_byte,
            "key": key_byte,
            "n_i": n_i,
            "n_h": n_h,
            "y_first_inverse": y_first,
            "n_l": n_l,
            "phi_raw": phi_raw,
            "phi_h": phi_h,
            "phi_first": phi_first,
            "phi_l": phi_l,
            "phi_i": phi_i,
            "n_next": n_next,
        })

        if verbose:
            print(
                f"{i:02d} |  {y_byte:02X}  | {n_i:02X}  | {n_h:X}  | {y_first:02X} | "
                f"{n_l:X}  | {pt_byte:02X} | {key_byte:02X} | {phi_raw:02X}  | "
                f"{phi_h:X}  | {phi_first:02X} | {phi_l:X}  |     {n_next:02X}"
            )

        n_i = n_next

    return bytes(plaintext)


def bytes_to_hex(data: bytes) -> str:
    return " ".join(f"{x:02X}" for x in data)


def main():
    automaton = load_automaton_from_text(AUTOMATON_TEXT)

    plaintext1 = bytes.fromhex("000102030405060708090A0B0C0D0E0F")
    plaintext2 = bytes.fromhex("010102030405060708090A0B0C0D0E0F")
    key = bytes.fromhex("D6AA74FDD2AF72FADAA678F1D6AB76FE")
    print("Plaintext1 :", bytes_to_hex(plaintext1))
    print("Plaintext2 :", bytes_to_hex(plaintext2))
    round_number = 1
    round_hash = compute_round_hash(key, round_number)

    print("Key        :", bytes_to_hex(key))
    print("Round r    :", round_number)
    print("H_r        :", round_hash.hex().upper())
    print("n0         :", f"{compute_n0(key, round_number):02X}")

    ciphertext1 = encrypt_block(plaintext1, key, automaton, verbose=True, block_name="Plaintext1")
    ciphertext2 = encrypt_block(plaintext2, key, automaton, verbose=True, block_name="Plaintext2")
    xor_c1_c2 = bytes(a ^ b for a, b in zip(ciphertext1, ciphertext2))

    print("\n=== Ciphertext before decryption ===")
    print("Ciphertext1:", bytes_to_hex(ciphertext1))
    print("Ciphertext2:", bytes_to_hex(ciphertext2))
    print("XOR C1^C2  :", bytes_to_hex(xor_c1_c2))

    decrypted_xor1 = decrypt_block(ciphertext1, key, automaton, round_number=round_number, verbose=True, block_name="Ciphertext1")
    decrypted_xor2 = decrypt_block(ciphertext2, key, automaton, round_number=round_number, verbose=True, block_name="Ciphertext2")

    print("\n=== Final values ===")
    print("Ciphertext1   :", bytes_to_hex(ciphertext1))
    print("Ciphertext2   :", bytes_to_hex(ciphertext2))
    print("XOR C1^C2     :", bytes_to_hex(xor_c1_c2))
    print("Decrypted1:", bytes_to_hex(decrypted_xor1))
    print("Decrypted2:", bytes_to_hex(decrypted_xor2))
    print("Check P1      :", decrypted_xor1 == plaintext1)
    print("Check P2      :", decrypted_xor2 == plaintext2)


if __name__ == "__main__":
    main()
