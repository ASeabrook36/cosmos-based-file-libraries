# IANA Time Zone Database 2026f — australasia

## Rule Aus

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Aus | 1917 | only | - | Jan | 1 | 2:00s | 1:00 | D |
| Aus | 1917 | only | - | Mar | lastSun | 2:00s | 0 | S |
| Aus | 1942 | only | - | Jan | 1 | 2:00s | 1:00 | D |
| Aus | 1942 | only | - | Mar | lastSun | 2:00s | 0 | S |
| Aus | 1942 | only | - | Sep | 27 | 2:00s | 1:00 | D |
| Aus | 1943 | 1944 | - | Mar | lastSun | 2:00s | 0 | S |
| Aus | 1943 | only | - | Oct | 3 | 2:00s | 1:00 | D |

## Rule AQ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AQ | 1971 | only | - | Oct | lastSun | 2:00s | 1:00 | D |
| AQ | 1972 | only | - | Feb | lastSun | 2:00s | 0 | S |
| AQ | 1989 | 1991 | - | Oct | lastSun | 2:00s | 1:00 | D |
| AQ | 1990 | 1992 | - | Mar | Sun>=1 | 2:00s | 0 | S |

## Zone Australia/Brisbane

| NAME | STDOFF | RULES | FORMAT | [UNTIL] |
| --- | --- | --- | --- | --- |
| Australia/Brisbane | 10:12:08 | - | LMT | 1895 |
|  | 10:00 | Aus | AE%sT | 1971 |
|  | 10:00 | AQ | AE%sT |  |

## Rule AN

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AN | 1971 | 1985 | - | Oct | lastSun | 2:00s | 1:00 | D |
| AN | 1972 | only | - | Feb | 27 | 2:00s | 0 | S |
| AN | 1973 | 1981 | - | Mar | Sun>=1 | 2:00s | 0 | S |
| AN | 1982 | only | - | Apr | Sun>=1 | 2:00s | 0 | S |
| AN | 1983 | 1985 | - | Mar | Sun>=1 | 2:00s | 0 | S |
| AN | 1986 | 1989 | - | Mar | Sun>=15 | 2:00s | 0 | S |
| AN | 1986 | only | - | Oct | 19 | 2:00s | 1:00 | D |
| AN | 1987 | 1999 | - | Oct | lastSun | 2:00s | 1:00 | D |
| AN | 1990 | 1995 | - | Mar | Sun>=1 | 2:00s | 0 | S |
| AN | 1996 | 2005 | - | Mar | lastSun | 2:00s | 0 | S |
| AN | 2000 | only | - | Aug | lastSun | 2:00s | 1:00 | D |
| AN | 2001 | 2007 | - | Oct | lastSun | 2:00s | 1:00 | D |
| AN | 2006 | only | - | Apr | Sun>=1 | 2:00s | 0 | S |
| AN | 2007 | only | - | Mar | lastSun | 2:00s | 0 | S |
| AN | 2008 | max | - | Apr | Sun>=1 | 2:00s | 0 | S |
| AN | 2008 | max | - | Oct | Sun>=1 | 2:00s | 1:00 | D |

## Zone Australia/Sydney

| NAME | STDOFF | RULES | FORMAT | [UNTIL] |
| --- | --- | --- | --- | --- |
| Australia/Sydney | 10:04:52 | - | LMT | 1895 Feb |
|  | 10:00 | Aus | AE%sT | 1971 |
|  | 10:00 | AN | AE%sT |  |

## Rule LH

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| LH | 1981 | 1984 | - | Oct | lastSun | 2:00 | 1:00 | - |
| LH | 1982 | 1985 | - | Mar | Sun>=1 | 2:00 | 0 | - |
| LH | 1985 | only | - | Oct | lastSun | 2:00 | 0:30 | - |
| LH | 1986 | 1989 | - | Mar | Sun>=15 | 2:00 | 0 | - |
| LH | 1986 | only | - | Oct | 19 | 2:00 | 0:30 | - |
| LH | 1987 | 1999 | - | Oct | lastSun | 2:00 | 0:30 | - |
| LH | 1990 | 1995 | - | Mar | Sun>=1 | 2:00 | 0 | - |
| LH | 1996 | 2005 | - | Mar | lastSun | 2:00 | 0 | - |
| LH | 2000 | only | - | Aug | lastSun | 2:00 | 0:30 | - |
| LH | 2001 | 2007 | - | Oct | lastSun | 2:00 | 0:30 | - |
| LH | 2006 | only | - | Apr | Sun>=1 | 2:00 | 0 | - |
| LH | 2007 | only | - | Mar | lastSun | 2:00 | 0 | - |
| LH | 2008 | max | - | Apr | Sun>=1 | 2:00 | 0 | - |
| LH | 2008 | max | - | Oct | Sun>=1 | 2:00 | 0:30 | - |

## Zone Australia/Lord_Howe

| NAME | STDOFF | RULES | FORMAT | [UNTIL] |
| --- | --- | --- | --- | --- |
| Australia/Lord_Howe | 10:36:20 | - | LMT | 1895 Feb |
|  | 10:00 | - | AEST | 1981 Mar |
|  | 10:30 | LH | %z | 1985 Jul |
|  | 10:30 | LH | %z |  |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1927 | only | - | Nov | 6 | 2:00 | 1:00 | S |
| NZ | 1928 | only | - | Mar | 4 | 2:00 | 0 | M |
| NZ | 1928 | 1933 | - | Oct | Sun>=8 | 2:00 | 0:30 | S |
| NZ | 1929 | 1933 | - | Mar | Sun>=15 | 2:00 | 0 | M |
| NZ | 1934 | 1940 | - | Apr | lastSun | 2:00 | 0 | M |
| NZ | 1934 | 1940 | - | Sep | lastSun | 2:00 | 0:30 | S |
| NZ | 1946 | only | - | Jan | 1 | 0:00 | 0 | S |
| NZ | 1974 | only | - | Nov | Sun>=1 | 2:00s | 1:00 | D |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1974 | only | - | Nov | Sun>=1 | 2:45s | 1:00 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1975 | only | - | Feb | lastSun | 2:00s | 0 | S |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1975 | only | - | Feb | lastSun | 2:45s | 0 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1975 | 1988 | - | Oct | lastSun | 2:00s | 1:00 | D |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1975 | 1988 | - | Oct | lastSun | 2:45s | 1:00 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1976 | 1989 | - | Mar | Sun>=1 | 2:00s | 0 | S |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1976 | 1989 | - | Mar | Sun>=1 | 2:45s | 0 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1989 | only | - | Oct | Sun>=8 | 2:00s | 1:00 | D |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1989 | only | - | Oct | Sun>=8 | 2:45s | 1:00 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1990 | 2006 | - | Oct | Sun>=1 | 2:00s | 1:00 | D |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1990 | 2006 | - | Oct | Sun>=1 | 2:45s | 1:00 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 1990 | 2007 | - | Mar | Sun>=15 | 2:00s | 0 | S |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 1990 | 2007 | - | Mar | Sun>=15 | 2:45s | 0 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 2007 | max | - | Sep | lastSun | 2:00s | 1:00 | D |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 2007 | max | - | Sep | lastSun | 2:45s | 1:00 | - |

## Rule NZ

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| NZ | 2008 | max | - | Apr | Sun>=1 | 2:00s | 0 | S |

## Rule Chatham

| NAME | FROM | TO | - | IN | ON | AT | SAVE | LETTER/S |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Chatham | 2008 | max | - | Apr | Sun>=1 | 2:45s | 0 | - |

## Zone Pacific/Auckland

| NAME | STDOFF | RULES | FORMAT | [UNTIL] |
| --- | --- | --- | --- | --- |
| Pacific/Auckland | 11:39:04 | - | LMT | 1868 Nov 2 |
|  | 11:30 | NZ | NZ%sT | 1946 Jan 1 |
|  | 12:00 | NZ | NZ%sT |  |

## Zone Pacific/Chatham

| NAME | STDOFF | RULES | FORMAT | [UNTIL] |
| --- | --- | --- | --- | --- |
| Pacific/Chatham | 12:13:48 | - | LMT | 1868 Nov 2 |
|  | 12:15 | - | %z | 1946 Jan 1 |
|  | 12:45 | Chatham | %z |  |

