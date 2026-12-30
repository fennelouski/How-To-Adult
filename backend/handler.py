"""Public editorial catalog; personal app activity never belongs in this store."""
import base64
from datetime import date, datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import struct
import unicodedata
import zlib
from urllib.parse import parse_qs, urlsplit

MAX_BYTES = 4 * 1024 * 1024
MAX_ARTICLES = 2000
CURRENT_KEY = "published/catalog.json"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
REVISION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}\Z")
ETAG = re.compile(r'"[A-Za-z0-9-]+"\Z')
COLOR_KEYS = {"teal", "orange", "green", "blue", "rose", "purple", "indigo"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
EDITOR_TOKEN = re.compile(r"hta_ed_[A-Za-z0-9_-]{43}\Z")


# ISO 3166-1 alpha-2 assigned codes; region is a user-selected country, not locale.
COUNTRY_CODES = frozenset('AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW'.split())
# Exact explicit editorial labels from the audited 273-guide live catalog.
# "*" is shared General; "" is an unresolved scope, excluded from v2.
LEGACY_SCOPE = {
    'Australia/New Zealand; Dyson V8 with star pre-filter A only': '',
    'Canada; Cuisinart CPT-122C and matching CPT-122BKC manual only': 'CA',
    'Colonie, New York, United States': 'US',
    'England': 'GB',
    'England, Northern Ireland and Wales': 'GB',
    'England: adult NHS acute or community hospital discharge': 'GB',
    'England; homes supplied with water by Thames Water': 'GB',
    'General': '*',
    'General: adult communication education': '*',
    'General; Nalgene 32 oz Wide Mouth Tritan Renew and plain Wide Mouth Cap only': '*',
    'General; United States shop example': '*',
    'General; macOS Tahoe 26, existing directly connected Time Machine disk': '*',
    'HEMA model 80.01.0105 (80010105), 220–240 V version only': '',
    'Netherlands': 'NL',
    'Netherlands; Utrecht is a labelled local example': 'NL',
    'St. Louis Public Library, Missouri, United States': 'US',
    'United Kingdom': 'GB',
    'United States': 'US',
    'United States — Los Angeles County, California; LA Metro Bus only': 'US',
    'United States — Washington state': 'US',
    'United States — Whirlpool dryers confirmed to use Use and Care Guide W10562352B': 'US',
    'United States; Bruce Kennedale CM5733 original unwaxed factory finish / WS109 example only': 'US',
    'United States; a health plan’s explanation of benefits after care': 'US',
    'United States; adaptable informal social guidance, with the host’s event customs taking priority': 'US',
    'United States; adults making an individual change of address between ordinary domestic residential addresses': 'US',
    'United States; grocery price comparison, not a claim about any state pricing law': 'US',
    'United States; identified common foliage plants in ordinary potting mix; routine small-pot work': 'US',
    'United States; issuing federal, state, territory or local court instructions control': 'US',
    'United States; ordinary adult knitted socks only': 'US',
    'United States; ordinary adult work and career conversations': 'US',
    'United States; ordinary domestic greeting cards': 'US',
    'United States; ordinary domestic prepaid USPS returns': 'US',
    'United States; ordinary gravity-fed household toilets': 'US',
    'United States; ordinary nonacademic job applications': 'US',
    'United States; routine household refrigerator checks': 'US',
    'United States; state and territory rules differ': 'US',
    'United States; state, territory and local election rules differ': 'US',
    'United States; state, territory, county and vehicle rules differ': 'US',
}

# Audited legacy body digests, pinned to the exact 2026-10-05 live catalog.
# A changed/new legacy guide does not inherit eligibility from its old label.
LEGACY_BODY_SCOPES = {}
for _scope, _packed in {
    '*': (
        'AAirv1LOGns53XfVpUyynhuqqqFRpNiXlXTsdVsdI9kAjHlGfAYtZeI697IFjV/DU8xa4czKVW1TcxlujEFvHQKMl8+ttV7idXsP'
        'CLtuygnV6p4b4NLJkajny/05zKOUBgnKKtYFUM51UHsQSawLLcGd2fywUtcphde+jPjooxYH+FdXxHltZzuCKRyDZe1VYkGjVl8w'
        'kpWmTq7o7zJDCQsi9seIqWz+M02LNImaqAkX57p5NnhVOgH83t4ngleMEOIaLG946kFNzQ7vwvJegsh2hh+VOeHL+UiUXh6CRLwT'
        'vUFRcOEp2R1fI3r+VQs3WnrdGwbjvJ9CjCKzjMhkFRPJJc8UdqcXnpMAw6PeEgv1Ly3cGjFFnevPPH+w761gFi31HwvjGe9iIOoa'
        'kxo+KOmJc/ny3YWjEm+/4/gFfnkWulZo1StDgvGQhHtCC2ooOxIQrIF2gJwEJtJs9LdiLBbA9poQG0L7052ttYX5AUxEd1sP4o+f'
        'fvpJUzFl7shCGPYUqOGT72vRZ0dZ3+FbLj1MFj3ct9NZutSRvutJUmMd1u8W4QCmmgk561iSacVQIgpjb5YB5p+ZLr6bspppLx/8'
        'QEhVBS774hVuyScB0dW4Fk7ueThYOVdiIzO0tme/IJHM/JyHu0iNOKcSMffGHtSjGgcpeJkH1/YFmCgultwis1RPc7ejPVyfOpUU'
        '4XBA8Gv288sdMX/2ubY0X8shUCK6QTrR19hP3sUmm/ejlDUSz0FOCK7Pm8Xq65sSGEUMJmh/rwyV0e29Yy4iV8E/h1rAaIMZLt5u'
        'Er/8avelbJwoMzZkKJISx3dwLP3pKs92Xh/k8TnUGqprB+wkVi8DfSg8r7cJjYj/zUzz59vDT7kmLXcwPjFNQxVkSsebdoiMLV4f'
        'IAssF1WEZEmVbI9QIl2uEfKgk31WrTnJla7ltdYuI5RZgAlkCUS5K1JbTMGTJdAetlL7DFX/J4KPusDJEi7TIHHwqvVX1DZm0JJM'
        '+knD+FRD5jPI7FFSpPld+oE9MVOVytVubtqm0P8rgufd2WiUkI7NSxkYoxJu5U/j62oxl2Yrf88i6YiWFzgTsBDEUAxXWrTEsiGf'
        'KsPfdjoO9zGeY4yx33aHn/rzKDgICL0qCjQXqvhzgWoqYmESq8kKMmYf3nWejYae5P/4/Z2vzdrVFOeySZETpX8G8HazV+Y0zuGO'
        'nfscSmFVjdg0LT4qSaDe+s0PIeIv+EAlzCAM3jV6UADYtCs495juQNzxyY6YVMNShS0hBXZSeOUsHtU5NmtDAR9DAG/Wq7GHSo5K'
        'jrWSo7DkkBmxwhwo2ZouT0Y4EMye7mOlT+GLAWBT/J8qv5qrgTO+IaQMNM9lMuxjYTi5Hn5x1m6ARoChokQODlmUXQpaJzzt5onY'
        'rE+c2n7dOOLRSzMjOoZZ7KgqwmqyJsZMI/WT5kfdMOLVKhEAGiI45+28x16ucmzYajbgQrxD3HPJrML6vQ5rKhhDdw0xPTt6T7CI'
        'iV3JAvYdE+DDOKc9KKwi80WKrDQ796Czd4vjP3TSeorYR8Uhq+f8E9w97fnJ0hGbVUqFu6DGfdXwQjBAj/1m6yIBtUV9ebcUdIN5'
        '2sGj/oy/cfa/lP6FJRjt9ETsQprgw2CSJ5XUYJcXHXoDKxIM8JYgHbfXNJq1jA0QRWbQl2UswBdNxsuTld0866ap4P2/bTJOGCtY'
        'QPvgK7pFv46qcj8S/XRkSdJR1a8rlzJHOBxAu8UWladFrFw/f0luZrq5y/mWLx/yXmRN36IUtYY9vlWYGNZUhN+3R6U3S0sXJhxS'
        'IBspmMn06W4/LXQ5aWov7pvqv0sJQni9TddM3K3J4ZB7ZeLYt1TCOe3Z+yOgDZexeochoBk0qjaWtU37Q8J+ze9HAwebh+jpjjU3'
        'soqzeE/VlXe3kOuTs5WFTgzdnSMloG/tgvxZL7IWQD2iXVa+R6K1IsnfihDsCVFO7kGFSlBdh2X5oZliQj/URmsJejaSkcNrvukj'
        'IwK6vFAFNHy8t38cNHRk+lw2sj060pMv+H2aUcbbAhSVkhfgUMcblgCHD3Brzn0q0Z8zc76xPlaXDg8IAOdP33uLQ+RRQWunCPCW'
        '1whHTCC1bf9r7KpxfZWm0RN1JyjbmH/2GVJkAV+X+Ep2zrki7nADeWnYl+s12D2nufGO1ZHR6DpAUx0IDr2jeW9A73RP71FsYxpz'
        'h5Yx+m5TQ5feeUD9kChTc54kbs1IQ+QhUe6UAGkSn/8Es1yWKqByCYH+5NciyVVQRra8IgqYp5mEiDRZpkOcm9K2gTk8PYjffkfr'
        '5wlbVrSR6ZvaIkzxKPUI7Us75FoUGKCcSmz46GajjEXHedhXYj7t5s7xxh3NcfJGv9r/EyL9Lpexu7C5j9WHCGo6LVeJA9OnYaDa'
        'OXmGvm7i28NGauZtTVcyPzEbiZ7sHcO+V4ynPLegmiZO52XoPVavnk8vEP0gUFf3i/gqBmHsgi5YovYzSULfcqUbqKjaRCYNTTIN'
        'jU1iPMZ1idUOzAIq7lrV36O7gPgJhM2PkKdpWuwhEq1SpW7LwE0GYEYozQI8XaTKkU1liG6kzZSX55slAaEeydFDcvD9Wgr/shmT'
        'J39ebZJQmfOfm01fbruOxxEnw6yE8e0k88d4YaVzBwRZYGBVhay5lWsUP4FluMfkDcXwx/SpdyGFd0jErOzJ+yH2YPAOzuqqGGo7'
        'DLJ242ScL+y8elktOsjLPpKqqLsMDdlhWOoJaPEwBtvY5JLolxH2ha0NLfHsbYK6adptzwPRm2IhMWDErlIxripv5YgoBNJ8aW2E'
        'cUFnymcZyj2BaMcTZWxBPqE0FvMxKxCMGWfJgZk2icKtxlC5h7bVrYc86Hpl+qMIPgpCV0Q4ciW+g6fp5AXkIFdU00olqnJwsnBI'
        'QGbzQxbxrQXWSEr5lGAbJRBxVN2OgNE9I3VE/B3xvtBDZ7HtCpgMJzalXDD3H/lpSU7ku913y5DKIK9PLJ6j2D9oNxI+dNlvfNas'
        'rSU+tb8rPjaoMrU6oGAbdMqraNVAjm04V632dWcov8VV7nEYtXGo4aF+7EV9TPlqPZbR1CyNbbExIWks1dyzX7It8jLrLWBnYMpP'
        'GoXKjufMrk3PjXpttUBT56QZUzXbUua6oYVF+khLUSe1JR3lpQwhGRsjAW73KG4iNr09Tekkx1DdoGNojug+tgVz6EFBHF42UV54'
        'cdGiOLv864OR0jmDlXzR16e74AI+kJHqw75YIeSLqxFySDPLlt5192pjkOpLKEXZqy8VDPxYoiFozir4TZZHlnLRvcp4evlbTkUQ'
        'I6cEyTJpTe1bgfoNUnevKtGGpzE0c7oe+R9leaVgFy6L9NtbS732gpKAdmKDnYr7n0Loi7N0McGI5AvU9CM8Kryr3qeW9XjLj7CG'
        'i06ILUoFSQnFUHR2i6YWAm+YGWzNqIGfhUnYnYsdzFPXR+rHsj9LfpzAdP1jQOVVtLC0zz+4tl/8qgEHtpXEB8VPlxgany+g4/d1'
        'aMk8ayoP4bk+HGBcHSvxOvTVhYTVTJQXpcwhXAbVJ3lX5V/bvIKmb+byGdDGgCKItyncM9OKHJ5qdgERhNRefCCfDK9LAoTwsrQs'
        'rj8fw6FI2rsG98HtEZNiJe41WyJ+yCD2E7/rO/6dmG1aJBWBQiFWZV/CA384IV2RnoClvn87Hn9YOdzwZWbXBWZe7Hbg5/ZoFja0'
        'Oend2KPAdGlXgFHpD4TW5eQ52mmPn5t4kDKTDper0M0K6WfPmQNSiIKFJ9X1TKmFNPoSaDCNK6f1YraTUdXJ642972Yih7u63IVx'
        'Tu1qej080RizpyAw8DKK70prXKrHf6sZHvuk5+J/hXXvlY01Uq4YWsc73MzQEw2bC/wkCyWyh5kSqidC/c2G5TNZ46Aab/3IaYml'
        'yO8QXC8B4WBr9Y3CqSNGKemseIflYiY8saFc363WufIpFyC3gnD8br6ZmoVUl+ERQWm7iRLlpbrOZwvR5wxDS2des3rvZAWk6NER'
        'c83uAN7wSteKmei4EGeBWBTemPZGdPBvRpLUSbLWv9Bzo/dRiSPql40fdFPPgAdp33AxLUmZ0Yq3ZYkzg6tDdxDXqN1uoS4sjWQY'
        '9aSQeyienjon0CV28Mzlzd0VpJo7JDSQRjDsa7mPRCluYA87moYjjVxvM7nLrtHP7JtRWbAJ9b7aUc731JJrHO0L9QDazk7IvaJl'
        'Fk/JrDyCl7UTTmXx18U1po7+lDXOBYMMByicgUwr/2xde1kVeuSYHjiRzslv3LxdIZ2UU6orOnqUFIqq5qCERT/CFByRzQdqpT1k'
        '5G+GMP4VX5V0OKDuSc088i8SocK4wEgINqyrN3wXuRFyZ4S2ISV6mG72C4Tew7q77UfoVj1skgUYaYNp3P5HaCnNLs9OSeGZ5ne3'
        'VjFff2IkaJBVm6cLJQZQQDPI3P1+554rw9gcWpnxbn+jXMfIxLgQNZAp8x9JWK96xHBGvASa9cCAG3v1mmWuZkZqoTFfWGmC9Y6P'
        'NtfsKGR+QLF0PlOtQDPA04WavaFYvgxvCXKvUno5SVl708dfI0BRoEqrBjnvOutN3ZuihWlNPmy5fgOwxM2euPCnTgKztASqvc8O'
        'PM+evJ1SnhGGmaIPPsseOoSYME9fBW3xPZM9LOIa2wwKobiSHACfn6o1NuJgFNCNj4putKF0Yw5uW9cZpky3/ABRuFrVkqCq5zPG'
        'cr7opRtpJrydu4qz1QJbAAX3M/qcvk3aQRhOoZTreeVLjHkqD3unQjMQ4W3iSao+R4wcdQtgV8xkPBih9BFoNdhkUzx07OSYtxdr'
        'dkKNGPd4jrnIFoL4tgvJGqLtpylCbUueD5Ys/rv4FNiX0tg00lxm3D5ZvsrdICtPo9/1+1IBMqtvKz0A2LaElMF7h1gMNiqwQuNj'
        'dSG+VSWlwQauFt+c9O7Z8ifrfpK9Ig/eIMiMaN7Suz/PVuMnX6Xgor/lejY1Vf10U8gQZICYIWy7pRf5N7GHsSi2u4lRprFnnLj/'
        'lmHTkeK0IP6tC1DJCOvrc5Q2ZZ6dFF5u3r+nyWiNhyHKQdXescDAAIXLzE52MAjV6iCQ9AOqcABP3afPibZS62yAlU6VcB8bNy6+'
        'w1TehrmLB7RZp9RDePSMqNEIjI7ACHQk9pg1lQ/HXLV0D+21btcm23LSLNvBxLGp/SWtVedgljK0XHkUnL2U1vfxl934c+Sj0x1A'
        'vyBKP6sXRIu9A/AfNtkavRyY0I9BmY7msYjjSbASVdCLAW45rA2MqYkg8JKkeot0OQGQBGzmny1eNd9xUJn9J8OmljisoyNFeQ7t'
        'f+d3Ayfho2tEP16g0LAQrQu4urZ6qcS4kaymVy0r1fkaQWYZzFmyE00hBDnwjo/il+6wLhkmMsz5rep15JP90I/q2OJwKoIhtU5k'
        'LKM97doC+9TVCmQ8bmqvuJ9V/WWIa8GAm6nIJE9V/Nl4pEBJM1qexausREj8RLEOOrOYPcHAKK4konMW2xLm3aHuXGgZAPU6o0o/'
        'QjNmtuWnnxCH3/wROaRpz9al9SkClyqgljvF7HYd641djXG6NOjD3GU02RIp2OMtkSN1y0cug8V0M/5jLNa59oLMuLq2UVMHmgAH'
        'frkZNiOQfyAylwZcObxkQBH0UNaCyXcUuwfpAUaR6jG9h2jsnu9yacOfwo+XDupD6zi7sXBeLGG7lyap1Iheympoppuaq0Mce7eI'
        'q+jMVWjaDdhr0fRzUrxoZvOrNX2QrrxIQ9MSyzRyp6S88tyCFVCH7lIYHuojvH1a9a2KSXqADOO+ngHh5ziwRXUxGXgZy87C+fVt'
        'Y+K8q4T5p2mVzQ5fXnpUW6/WP58pN170bbsPjC27Hp9lOr/jLpys8gtzNt0IhkSfyhqGTiBvUVGxZPjlmqYSkT+/wBINNvpsMtWZ'
        'Tw10TxBCC8X2o5R+s2s0uiTNixmSR83ARpKLVtU1y9VjgR6mEmSdwHG5YfNMYfp7TMzsciBvl8BZSh7VBbGl6NJF3SA5O5raGF3Y'
        '0brgoLVgQwiSx3GxwXYi3FgJ8EXIrNPy51FRVTobADIzpqwPTXxsVsDvdvHBkTqyH6U7iwv92CM29gabMEVdKVQUvi6m8mF8ha2d'
        '6cOMqRT5p0aynPQWTk8UJUrHRuDLVDG6XOopxmqP4RXWw88kdvBIw/Y/QzIJdFYvLrIzrca0J3fBLV1ZnoHqbhbF9/1MHHZ3LqNC'
        'GEajx2hvsQDJ6CN96AIl8guYu1vgoMZcQfOF+3ugegFnaXBgHj+NGtaL6GtZVWgojdAd09zuxpmv07OMOH+hCBLvg9/q49eNaPxT'
        'UQyEZxVoTqi16pzHxUZ8GbgBnaaWlvXepVLo30IjLnTiZDhKDNhuYaxMRcf6u12+udvwAOXHNpN8uj4hgBjCnENPzTSHzNfc48sM'
        'yA/Q1r1AfAbNIaai2LForvSmZINTshBVP8cFUQyp7LDLWW4X0Ee60NhYVGYOAlACPLHN9c2p51u0BnP6JGduqsuM+bNJ2E1hrkO6'
        'FVJ80WBBb1W7lWF/PhohO3mzYasCzOSxpRgZsEqgpY3q2HZ4EAbr20Le3e569LaHqZamdO/OKPTiZjBs75y1S4FBf4jMvaqhxpvJ'
        'KIj5+X/V5fbdSc447w9Yv/Gtu2gJIuhidHXqIa011HFuHrN7ACkjIt6bz4UXxvs+bLc+IP+dm71OyCUib7XsUWNN4vz1uA4cIsvP'
        'mDiCr5tbDB9MGKQ6Hk5QSQ0US5tSbOBkWiQjb/HRBNK7CGS0A421Y+FUXL4OtdAmFQoluraQLtTesRMH/r3y1ZKG5kSRKXEEIAI+'
        'SOZosQbBek3Pcz90aSQmTDkWfDrX9hv4e+sI6cAuM2rVyMeBs8007ueR8G6aMcmHzw/XUNiSVijmURWdU+1R8b7hAo60Nq1HQT9E'
        'heAXzil+dCUq2J1Rm7zXPqmkBLi0XYalRxDqHHZ7CgZyOSH+gV6ySBzZMicWCNtIt4964FJzuLjznXOL+Jba0hj85wPxnwlSCdtW'
        'UjNum+PgFGfn26Hu4WLblBKd51dNriHKbX9vvnG/27QMV3BT11jJRs1xWOVeK+j0gJYxyRUfnqdblsfwYpndPMSOpiELo7ath710'
        'V87Tp+a2yITCHY5MXVmb5nP+I98tA2mWqpsYwp8EBfxowGbJiSEZy3883FczSs61uQia4GyykyRXpXoMyRK5lPdFfdTntUpGn1zX'
        'U2PtG0bPCkjiJ5CTC55zvmU8fZYvs5aQGNzcMgEKsJWXb2f0djs4u+JJ9/Tm9ddwPyl7QiIV9tsWAqOCVbdeo0qN+C4Ae7+L4www'
        'hIK2VgkxiVtCJejXZt0bcwcC8+pi4IBjHcvUAaLlFHmZijIZUldosLafN65BxSVW/HycJCyujjOuArEBruU4DRmFwqBixjnNtwjm'
        '5usUjaH27bGllj1HQlJ4l77A5dF2fk3b3sW3VaAOX6CKrO/LAphZo3XgQS6CMyn5TyPpLLmQinWNs1iOrmjc0o4CNFjQF91+3Hhz'
        'lLbWgbdWRemn/ONYoR1z7VNG/gQbynfCfXueuIq61WuMALZ8cOZD6coVj9EfNzaGKqH43sinKva9pyyJmMND+vP4kmvh6jLrzcTB'
        'ZUA/pcilUDOWWkj5JWxhVRAE4uzpEjuw9yaa0uy4GrHdHVtUPMeKF02xUCwH+MMFkr1JOpwCH24ZY6hD747//4ckM3IbR9K8OAv6'
        'B6oe9+yn/dG3pT7VAwIROFzzLc0rd/fqDGoBtpdlkYxECrj3+dNWlBWU2B+n8koOgfO8+oJ0U8JqwxtS9vlx+SyZfj3IXYrIYoUr'
        'ogzQu8tm89Dl5iMqdpFhypcYfTNUPLSiWnURvULOV4CFAfO6lyn0WBodvK9te549HN51HBAq/nNMPa5J6MKy9BmRwcd87/bNdTHl'
        'm54mB7Sc+Kda/eBhIt0PWCtXKn8R3wF0sS7w92cPiy0rtfQL7vPq6gadA6sXGz8A2A0RwwTuRF1ozSv7CwrPGAmZeKouMhsAHx6j'
        'Ny0XDKfVZ8tXUD/hIyx9UP0HoER7PkQGOZ08xQ8RnyZo8OXAz/ZaMXlSBGoVJsEc/qoUsL8xvtU+15imkAlRPVT+6Vb3tnmR1T56'
        'KSUo8Wv/03BA/1X87PRfaOGI2dxeIkNh1Ey2yJkCwHHIwk3mEQ=='
    ),
    'CA': (
        'yMzN2HA1cnzB6E+XlTBrBUFr0Le3th3WjYctL67FHPg='
    ),
    'GB': (
        'FZe/LE/UHz6+x7CWW8ZQb+tRvCVNSdTlgqXDvHdG33IchHDc1dQaUta6HOQZrF/Gc/cSj3MzHyzZCuU4onfb5iBhtIwCmxn/JiX7'
        '9Gy9kdpHSGaEBHcedrPbD25l6M2RjpuyWdBlhlX8SJoPPJz7fkc9tLU9UHLN3xmiojFG3UWsClNw46o7qz9QjrqKztXEiX48fuLh'
        'oHcilbZj4nsindr3YkyMP7j+XH7XAwYmR1Dl5acPU9eqphWNRFi4iwBP+hSdQg7GjuGvsLb2U5iEcWWykDURFdTR0GpdQVsxiST+'
        'kQoScGhRd1D7jUmvCYJfTFBd6rvcJqIoYpWsj/6Ntg=='
    ),
    'NL': (
        'FR4U72fr8xGpxhPyQB/sJDzUBe60ZWRViuVSQfFPunwgDUob7BcVekCTjnTNMfQIrG4F5aYxvDwolX4Sfk2Bq1ZqYie7U1mB4F9G'
        'wbgFdg2ln6c7LOhpgraGegbmxDX2deadU6P9EHzEdpYuSjnCIo5MTbMInNXzi07o0s3JkaOPQ0onjCDK2HkNpi0Fv1SNJ+D8PGvE'
        'YItQCRrNO4ElWg=='
    ),
    'US': (
        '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'
        'Ho6UDHxklv7CKjzW'
    ),
}.items():
    _data = base64.b64decode(_packed)
    LEGACY_BODY_SCOPES.update({_data[i:i+32]: _scope for i in range(0, len(_data), 32)})

class CatalogError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def decode_json(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise CatalogError("The catalog exceeds the 4 MB publication limit.", 413)

    def object_pairs(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise CatalogError("Duplicate JSON fields are not supported.")
            value[key] = item
        return value

    def invalid_constant(_):
        raise CatalogError("Use finite JSON numbers.")

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=object_pairs,
                          parse_constant=invalid_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        raise CatalogError("Use a valid UTF-8 JSON catalog.") from error


def fields(value, required, label):
    if not isinstance(value, dict) or set(value) != set(required):
        raise CatalogError(label + " has missing or unsupported fields.")


def text(value, label, maximum=300, allow_empty=False):
    if not isinstance(value, str) or len(value) > maximum or (not allow_empty and not value.strip()):
        raise CatalogError(label + " must contain readable text within its length limit.")
    if any(unicodedata.category(char) == "Cc" and char not in "\n\t" for char in value):
        raise CatalogError(label + " contains control characters.")


def slug(value, label):
    if not isinstance(value, str) or len(value) > 100 or not SLUG.fullmatch(value):
        raise CatalogError(label + " must be a lowercase hyphenated ID.")


def string_list(value, label, count, maximum):
    if not isinstance(value, list) or len(value) > count:
        raise CatalogError(label + " has too many items.")
    for item in value:
        text(item, label, maximum)
    if len(set(value)) != len(value):
        raise CatalogError(label + " must not contain duplicate items.")


def iso_date(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise CatalogError(label + " must use YYYY-MM-DD.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise CatalogError(label + " is not a valid date.") from error


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", value):
        raise CatalogError("publishedAt must be an ISO 8601 UTC timestamp ending in Z.")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as error:
        raise CatalogError("publishedAt is not a valid timestamp.") from error


def source_url(value):
    text(value, "Source URL", 2048)
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise CatalogError("Sources must use public HTTPS URLs without credentials.")
        if "." not in host or host.endswith((".local", ".localhost", ".internal", ".invalid", ".test")):
            raise CatalogError("Sources must use public HTTPS URLs.")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise CatalogError("Sources must use public HTTPS URLs.")
        if any(ord(char) <= 32 for char in value):
            raise CatalogError("Source URLs cannot contain spaces or control characters.")
        sensitive = {"token", "password", "secret", "key", "auth", "access_token", "api_key", "signature", "jwt", "session"}
        if any(key.casefold() in sensitive for key in parse_qs(parsed.query, keep_blank_values=True)):
            raise CatalogError("Sources cannot contain credentials or access tokens.")
    except (ValueError, UnicodeError) as error:
        raise CatalogError("Use a valid public HTTPS source URL.") from error


def validate_catalog(value, now=None):
    fields(value, {"schemaVersion", "revision", "publishedAt", "categories", "articles"}, "Catalog")
    if type(value["schemaVersion"]) is not int or value["schemaVersion"] != 1:
        raise CatalogError("Only catalog schema version 1 is supported.")
    if not isinstance(value["revision"], str) or not REVISION.fullmatch(value["revision"]):
        raise CatalogError("revision must be a unique safe publication ID.")
    published = timestamp(value["publishedAt"])
    now = now or datetime.now(timezone.utc)
    if published > now:
        raise CatalogError("Future publication timestamps are not supported.")
    categories = value["categories"]
    if not isinstance(categories, list) or not 1 <= len(categories) <= 30:
        raise CatalogError("Use between 1 and 30 categories.")
    category_ids = set()
    for category in categories:
        fields(category, {"id", "title", "symbol", "colorKey"}, "Category")
        slug(category["id"], "Category ID")
        if category["id"] in category_ids:
            raise CatalogError("Category IDs must be unique.")
        category_ids.add(category["id"])
        text(category["title"], "Category title", 80)
        text(category["symbol"], "Category symbol", 80)
        if not isinstance(category["colorKey"], str) or category["colorKey"] not in COLOR_KEYS:
            raise CatalogError("Category colorKey is unsupported.")
    articles = value["articles"]
    if not isinstance(articles, list) or not 1 <= len(articles) <= MAX_ARTICLES:
        raise CatalogError("Use between 1 and 2000 articles.")
    article_ids = set()
    article_fields = {"id", "title", "summary", "categoryID", "symbol", "minutes", "jurisdiction", "updatedAt", "tags", "tools", "steps", "cautions", "sources"}
    for article in articles:
        fields(article, article_fields | ({"regionScope"} if isinstance(article, dict) and "regionScope" in article else set()), "Article")
        slug(article["id"], "Article ID")
        if article["id"] in article_ids:
            raise CatalogError("Article IDs must be unique.")
        article_ids.add(article["id"])
        text(article["title"], "Article title", 160)
        text(article["summary"], "Article summary", 500)
        text(article["symbol"], "Article symbol", 80)
        text(article["jurisdiction"], "Jurisdiction", 120)
        if "regionScope" in article:
            validate_region_scope(article)
        if not isinstance(article["categoryID"], str) or article["categoryID"] not in category_ids:
            raise CatalogError("Every article must reference an existing category.")
        if type(article["minutes"]) is not int or not 1 <= article["minutes"] <= 1440:
            raise CatalogError("minutes must be a whole number from 1 to 1440.")
        if iso_date(article["updatedAt"], "updatedAt") > published.date():
            raise CatalogError("Article updates cannot be later than publication.")
        string_list(article["tags"], "Tags", 30, 80)
        string_list(article["tools"], "Tools", 30, 240)
        string_list(article["cautions"], "Cautions", 20, 2000)
        steps = article["steps"]
        if not isinstance(steps, list) or not 2 <= len(steps) <= 40:
            raise CatalogError("Each guide needs between 2 and 40 steps.")
        step_ids = set()
        for step in steps:
            fields(step, {"id", "title", "body"}, "Step")
            slug(step["id"], "Step ID")
            if step["id"] in step_ids:
                raise CatalogError("Step IDs must be unique within an article.")
            step_ids.add(step["id"])
            text(step["title"], "Step title", 160)
            text(step["body"], "Step body", 8000)
        sources = article["sources"]
        if not isinstance(sources, list) or len(sources) > 30:
            raise CatalogError("An article can have at most 30 sources.")
        source_urls = set()
        for source in sources:
            fields(source, {"title", "url"}, "Source")
            text(source["title"], "Source title", 200)
            source_url(source["url"])
            if source["url"] in source_urls:
                raise CatalogError("Sources must not contain duplicate URLs.")
            source_urls.add(source["url"])
    if len(canonical(value)) > MAX_BYTES:
        raise CatalogError("The catalog exceeds the 4 MB publication limit.", 413)
    return value


class S3CatalogStore:
    """One AWS owner, immutable revision copies, and an atomic current catalog."""
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def get_key(self, key):
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchKey:
            return None
        body = response["Body"]
        try:
            data = body.read(MAX_BYTES + 1)
        finally:
            body.close()
        if len(data) > MAX_BYTES:
            raise CatalogError("Stored catalog exceeds its supported size.", 503)
        return data, response["ETag"]

    def get(self):
        return self.get_key(CURRENT_KEY)

    def conditional_put(self, key, data, expected=None, create=False,
                        content_type="application/json; charset=utf-8", cache="no-cache"):
        condition = {"IfNoneMatch": "*"} if create else {"IfMatch": expected}
        # S3 has no modeled PreconditionFailed subclass; its generated ClientError
        # is handled only for the two conditional-write outcomes we can resolve.
        try:
            response = self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
                ContentType=content_type, CacheControl=cache,
                ServerSideEncryption="AES256", **condition)
        except self.client.exceptions.ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in {"PreconditionFailed", "ConditionalRequestConflict"}:
                raise CatalogError("The catalog changed. Fetch the current ETag and review your update.", 412) from error
            raise
        return response["ETag"]

    def publish(self, catalog, expected=None, create=False):
        data = canonical(catalog)
        current = self.get()
        if (create and current is not None) or (not create and (current is None or current[1] != expected)):
            raise CatalogError("The catalog changed. Fetch the current ETag and review your update.", 412)
        if current is not None:
            previous_catalog = validate_catalog(decode_json(current[0]))
            if timestamp(catalog["publishedAt"]) < timestamp(previous_catalog["publishedAt"]):
                raise CatalogError("A new publication cannot have an earlier publishedAt than the live library.", 409)
            # IAM publication also carries forward compatible image associations.
            sidecar = "illustrations/" + catalog["revision"] + ".json"
            if self.get_key(sidecar) is None:
                previous = illustrations(self, previous_catalog)
                article_ids = {article["id"]: {step["id"] for step in article["steps"]} for article in catalog["articles"]}
                previous["items"] = [item for item in previous["items"] if item["guideID"] in article_ids and
                    (not item["stepID"] or item["stepID"] in article_ids[item["guideID"]])]
                previous["revision"] = catalog["revision"]
                immutable_put(self, sidecar, canonical(previous))
        history_key = "revisions/" + catalog["revision"] + ".json"
        try:
            self.conditional_put(history_key, data, create=True)
        except CatalogError as error:
            if error.status != 412:
                raise
            previous = self.get_key(history_key)
            if previous is None or previous[0] != data:
                raise CatalogError("A publication revision cannot be reused for different content.", 409) from error
        return self.conditional_put(CURRENT_KEY, data, expected, create)


def response(status, value=None, etag=None, source_revision="local", content_revision=None, cache="no-store"):
    headers = {"content-type": "application/json; charset=utf-8", "cache-control": cache,
               "x-content-type-options": "nosniff", "x-release-revision": source_revision}
    if etag:
        headers["etag"] = etag
    if content_revision:
        headers["x-catalog-revision"] = content_revision
    return {"statusCode": status, "headers": headers,
            "body": "" if value is None else canonical(value).decode("utf-8"), "isBase64Encoded": False}


def cache_matches(header, etag):
    return any(token.strip().removeprefix("W/") in {etag, "*"} for token in header.split(","))


def query_params(event, allowed=None):
    values = parse_qs(event.get("rawQueryString", ""), keep_blank_values=True)
    allowed = {"q", "category", "jurisdiction", "limit", "offset"} if allowed is None else allowed
    if set(values) - allowed or any(len(items) != 1 for items in values.values()):
        raise CatalogError("Use supported search parameters once each.", 400)
    return {key: items[0] for key, items in values.items()}


def article_summaries(catalog, query):
    needle = query.get("q", "").strip().casefold()
    text(needle, "Search", 160, allow_empty=True)
    category = query.get("category", "")
    if category and category not in {item["id"] for item in catalog["categories"]}:
        raise CatalogError("Choose an existing category.", 400)
    jurisdiction = query.get("jurisdiction", "").strip().casefold()
    text(jurisdiction, "Jurisdiction", 120, allow_empty=True)
    try:
        limit = int(query.get("limit", "50"))
        offset = int(query.get("offset", "0"))
    except ValueError as error:
        raise CatalogError("limit and offset must be whole numbers.", 400) from error
    if not 1 <= limit <= 100 or not 0 <= offset <= MAX_ARTICLES:
        raise CatalogError("Use limit 1–100 and offset 0–2000.", 400)
    matches = []
    for article in catalog["articles"]:
        searchable = " ".join([article["title"], article["summary"], *article["tags"]]).casefold()
        if category and article["categoryID"] != category:
            continue
        if jurisdiction and article["jurisdiction"].casefold() != jurisdiction:
            continue
        if not all(word in searchable for word in needle.split()):
            continue
        matches.append({key: article[key] for key in ("id", "title", "summary", "categoryID", "symbol", "minutes", "jurisdiction", "updatedAt", "tags")})
    return {"schemaVersion": 1, "revision": catalog["revision"], "total": len(matches),
            "offset": offset, "limit": limit, "articles": matches[offset:offset + limit],
            "nextOffset": offset + limit if offset + limit < len(matches) else None}



def validate_region_scope(article):
    scope = article["regionScope"]
    fields(scope, {"sharedGeneral", "countryCodes"}, "Region scope")
    codes = scope["countryCodes"]
    if (type(scope["sharedGeneral"]) is not bool or not isinstance(codes, list)
            or any(not isinstance(code, str) or code not in COUNTRY_CODES for code in codes)
            or sorted(set(codes)) != codes or (scope["sharedGeneral"] and codes)):
        raise CatalogError("Use a General scope or sorted unique ISO country codes, not both.")
    legacy = LEGACY_SCOPE.get(article["jurisdiction"])
    explicit = "*" if scope["sharedGeneral"] else ",".join(codes)
    if legacy is not None and legacy != explicit:
        raise CatalogError("Region scope contradicts the guide's stated jurisdiction.")


def region_scope(article):
    if "regionScope" in article:
        scope = article["regionScope"]
        return scope["sharedGeneral"], tuple(scope["countryCodes"])
    legacy = LEGACY_BODY_SCOPES.get(hashlib.sha256(canonical(article)).digest(), "")
    return legacy == "*", tuple(legacy.split(",")) if legacy not in {"*", ""} else ()


def regional_read(event, path, catalog, store, headers, source_revision):
    search = path == "/v2/articles"
    query = query_params(event, {"region", "q", "category", "jurisdiction", "limit", "offset"} if search else {"region"})
    region = query.pop("region", "US")
    if not re.fullmatch(r"[A-Za-z]{2}", region):
        raise CatalogError("Choose a supported ISO alpha-2 region.", 400)
    region = region.upper()
    region = "GB" if region == "UK" else region
    if region not in COUNTRY_CODES:
        raise CatalogError("Choose a supported ISO alpha-2 region.", 400)
    shared, local = 0, 0
    eligible = []
    for article in catalog["articles"]:
        common, codes = region_scope(article)
        if common:
            shared += 1
        elif region in codes:
            local += 1
        else:
            continue
        eligible.append(article)
    view = {**catalog, "articles": eligible}
    context = {"viewVersion": 2, "region": region}
    if path == "/v2/catalog":
        value = {**view, **context, "sharedGuideCount": shared, "regionalGuideCount": local, "sharedOnly": local == 0}
    elif search:
        value = {**article_summaries(view, query), **context}
    elif path == "/v2/illustrations" or path.startswith("/v2/illustrations/"):
        if path != "/v2/illustrations" and path.rsplit("/", 1)[-1] != catalog["revision"]:
            raise CatalogError("Publication not found.", 404)
        manifest = illustrations(store, catalog)
        steps = {a["id"]: {step["id"] for step in a["steps"]} for a in eligible}
        value = {"schemaVersion": 1, "revision": catalog["revision"], **context,
                 "items": [item for item in manifest["items"] if item["guideID"] in steps and
                           (not item["stepID"] or item["stepID"] in steps[item["guideID"]])]}
    else:
        article = next((a for a in eligible if a["id"] == path.rsplit("/", 1)[-1]), None)
        if article is None:
            raise CatalogError("Guide not found.", 404)
        value = {"schemaVersion": 1, "revision": catalog["revision"], **context, "article": article}
    # V2 ETags can never act as the v1 publication precondition. Hash path and
    # canonical normalized scope even for identical common-only responses.
    etag = '"r2-' + hashlib.sha256(canonical([path, region, value])).hexdigest() + '"'
    # Prevent any shared proxy with an incomplete query-string cache key from
    # serving a foreign view. Private clients can revalidate using the ETag.
    cache = "private, no-cache"
    unchanged = cache_matches(headers.get("if-none-match", ""), etag)
    result = response(304 if unchanged else 200, None if unchanged else value,
                      etag, source_revision, catalog["revision"], cache=cache)
    result["headers"].update({"x-catalog-region": region, "x-catalog-view-version": "2"})
    return result


def request_bytes(event, maximum=MAX_BYTES):
    raw = event.get("body", "")
    if not isinstance(raw, str) or len(raw) > maximum * 2:
        raise CatalogError("Request exceeds its supported size.", 413)
    try:
        data = base64.b64decode(raw, validate=True) if event.get("isBase64Encoded") else raw.encode("utf-8")
    except (ValueError, UnicodeError) as error:
        raise CatalogError("Invalid request body.") from error
    if len(data) > maximum:
        raise CatalogError("Request exceeds its supported size.", 413)
    return data


def authorize_editor(headers, key_sha256):
    value = headers.get("authorization", "")
    token = value[7:] if value.startswith("Bearer ") else ""
    if not SHA256.fullmatch(key_sha256 or "") or not EDITOR_TOKEN.fullmatch(token) or not hmac.compare_digest(
            hashlib.sha256(token.encode("ascii")).hexdigest(), key_sha256):
        raise CatalogError("A valid content editor key is required.", 401)


def immutable_put(store, key, data, **options):
    try:
        return store.conditional_put(key, data, create=True, **options)
    except CatalogError as error:
        previous = store.get_key(key) if error.status == 412 else None
        if previous is None or previous[0] != data:
            raise CatalogError("This immutable asset or revision already has different content.", 409) from error
        return previous[1]


def png_dimensions(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise CatalogError("Upload a PNG image.", 415)
    offset, dimensions, compressed, ended, after_idat = 8, None, bytearray(), False, False
    while offset < len(data):
        if offset + 12 > len(data):
            raise CatalogError("Incomplete PNG image.")
        size = struct.unpack("!I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + size
        if end > len(data) or not re.fullmatch(b"[A-Za-z]{4}", kind):
            raise CatalogError("Invalid PNG chunk.")
        payload = data[offset + 8:end - 4]
        if zlib.crc32(kind + payload) & 0xffffffff != struct.unpack("!I", data[end - 4:end])[0]:
            raise CatalogError("PNG checksum mismatch.")
        if dimensions is None:
            if kind != b"IHDR" or size != 13:
                raise CatalogError("PNG must start with its image header.")
            width, height, depth, color, compression, filtering, interlace = struct.unpack("!IIBBBBB", payload)
            if not (1 <= width <= 4096 and 1 <= height <= 4096 and depth == 8 and color in (2, 6)
                    and compression == filtering == interlace == 0):
                raise CatalogError("Use a non-interlaced 8-bit RGB or RGBA PNG, at most 4096 × 4096.")
            dimensions = width, height, 3 if color == 2 else 4
        elif kind == b"IDAT":
            if after_idat:
                raise CatalogError("PNG image chunks must be consecutive.")
            compressed.extend(payload)
        elif kind == b"IEND":
            if size or end != len(data) or not compressed:
                raise CatalogError("Invalid PNG ending.")
            ended = True
        else:
            if kind == b"IHDR" or not kind[0] & 32:
                raise CatalogError("Unsupported PNG critical chunk.")
            after_idat = bool(compressed)
        offset = end
    if not ended:
        raise CatalogError("PNG needs a complete image and ending.")
    width, height, channels = dimensions
    expected = (width * channels + 1) * height
    try:
        decoder = zlib.decompressobj()
        pixels = decoder.decompress(bytes(compressed), expected + 1)
        if len(pixels) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError("invalid pixel length")
        if any(pixels[start] > 4 for start in range(0, expected, width * channels + 1)):
            raise ValueError("invalid row filter")
    except (zlib.error, ValueError) as error:
        raise CatalogError("PNG pixel data is incomplete or invalid.") from error
    return width, height


def illustrations(store, catalog):
    read = getattr(store, "get_key", lambda _: None)("illustrations/" + catalog["revision"] + ".json")
    return decode_json(read[0]) if read else {"schemaVersion": 1, "revision": catalog["revision"], "items": []}


def merge_illustrations(store, catalog, previous_catalog, items):
    if not isinstance(items, list) or len(items) > 100:
        raise CatalogError("A batch can associate at most 100 illustrations.")
    articles = {article["id"]: article for article in catalog["articles"]}
    merged = {(item["guideID"], item["stepID"]): item for item in illustrations(store, previous_catalog)["items"]}
    seen = set()
    for item in items:
        fields(item, {"guideID", "stepID", "assetSHA256", "altText", "caption", "creator", "license", "provenance"}, "Illustration")
        slug(item["guideID"], "Illustration guide ID")
        article = articles.get(item["guideID"])
        if article is None or not isinstance(item["stepID"], str) or (item["stepID"] and item["stepID"] not in {step["id"] for step in article["steps"]}):
            raise CatalogError("Illustrations must reference a current guide and optional step ID.")
        key = item["guideID"], item["stepID"]
        if key in seen:
            raise CatalogError("Use each guide/step illustration slot once per batch.")
        seen.add(key)
        digest = item["assetSHA256"]
        if not isinstance(digest, str) or not SHA256.fullmatch(digest) or store.get_key("assets/" + digest + ".png") is None:
            raise CatalogError("Upload the PNG before associating its SHA-256 with a guide.")
        for field, maximum in (("altText", 500), ("caption", 500), ("creator", 200), ("license", 300), ("provenance", 2000)):
            text(item[field], "Illustration " + field, maximum, allow_empty=field == "caption")
        merged[key] = item
    # Do not retain a step illustration after that step was explicitly removed.
    values = [value for key, value in sorted(merged.items()) if key[0] in articles and
              (not key[1] or key[1] in {step["id"] for step in articles[key[0]]["steps"]})]
    result = {"schemaVersion": 1, "revision": catalog["revision"], "items": values}
    if len(canonical(result)) > MAX_BYTES:
        raise CatalogError("The illustration manifest exceeds 4 MB.", 413)
    return result


def editor_publish(event, headers, store):
    expected = headers.get("if-match", "")
    if not ETAG.fullmatch(expected) or "if-none-match" in headers:
        raise CatalogError("Review the live catalog and send its quoted ETag in If-Match.", 428)
    if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise CatalogError("Publish an application/json guide batch.", 415)
    update = decode_json(request_bytes(event))
    fields(update, {"revision", "publishedAt", "articles", "categories", "replaceExisting", "illustrations"}, "Editor batch")
    if type(update["replaceExisting"]) is not bool or not isinstance(update["articles"], list) or not 1 <= len(update["articles"]) <= 25:
        raise CatalogError("Use 1–25 guides and a boolean replaceExisting.")
    if not isinstance(update["categories"], list) or len(update["categories"]) > 10:
        raise CatalogError("A batch may add at most 10 categories.")
    current = store.get()
    if current is None or current[1] != expected:
        raise CatalogError("The catalog changed. Fetch the current ETag and review your update.", 412)
    previous = validate_catalog(decode_json(current[0]))
    if update["revision"] == previous["revision"]:
        raise CatalogError("Use a new unique publication revision.", 409)
    catalog = decode_json(current[0])
    catalog.update(revision=update["revision"], publishedAt=update["publishedAt"])
    for key in ("categories", "articles"):
        merged = {item["id"]: item for item in catalog[key]}
        seen = set()
        for item in update[key]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] in seen:
                raise CatalogError("Batch IDs must be present and unique.")
            seen.add(item["id"])
            if item["id"] in merged and item != merged[item["id"]] and (key == "categories" or not update["replaceExisting"]):
                raise CatalogError("Existing guides need replaceExisting: true; existing categories cannot be changed.", 409)
            merged[item["id"]] = item
        catalog[key] = list(merged.values())
    validate_catalog(catalog)
    if timestamp(catalog["publishedAt"]) <= timestamp(previous["publishedAt"]):
        raise CatalogError("Use a publishedAt strictly later than the live publication.", 409)
    if store.get_key("revisions/" + catalog["revision"] + ".json") is not None:
        raise CatalogError("A publication revision has already been used. Prepare a new revision.", 409)
    manifest = merge_illustrations(store, catalog, previous, update["illustrations"])
    immutable_put(store, "illustrations/" + catalog["revision"] + ".json", canonical(manifest))
    etag = store.publish(catalog, expected)
    return catalog, etag


def handle(event, store, source_revision="local", conditional_writes=True, editor_key_sha256=""):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "")
    headers = {key.casefold(): value for key, value in event.get("headers", {}).items()}
    try:
        if path.startswith("/v1/editor/"):
            authorize_editor(headers, editor_key_sha256)
            if event.get("rawQueryString"):
                raise CatalogError("Editor routes do not accept query parameters.", 400)
            if method == "GET" and path == "/v1/editor/status":
                current = store.get()
                catalog = validate_catalog(decode_json(current[0])) if current else None
                return response(200, {"schemaVersion": 1, "scopes": ["guides:upsert", "assets:create"],
                    "maxGuidesPerBatch": 25, "maxImageBytes": MAX_IMAGE_BYTES, "imageFormat": "PNG RGB/RGBA 8-bit non-interlaced",
                    "catalogRevision": catalog["revision"] if catalog else None,
                    "conditionalWritesSupported": conditional_writes}, source_revision=source_revision)
            if not conditional_writes:
                raise CatalogError("Storage needs conditional-write support before editing.", 503)
            asset = re.fullmatch(r"/v1/editor/assets/([0-9a-f]{64})", path)
            if method == "PUT" and asset:
                if headers.get("content-type", "").lower() != "image/png":
                    raise CatalogError("Upload with Content-Type: image/png.", 415)
                data = request_bytes(event, MAX_IMAGE_BYTES)
                digest = hashlib.sha256(data).hexdigest()
                if digest != asset[1]:
                    raise CatalogError("The asset path must match the PNG SHA-256.")
                width, height = png_dimensions(data)
                etag = immutable_put(store, "assets/" + digest + ".png", data, content_type="image/png", cache="public, max-age=31536000, immutable")
                return response(200, {"assetSHA256": digest, "path": "/v1/assets/" + digest, "width": width, "height": height}, etag, source_revision)
            if method == "POST" and path == "/v1/editor/guides":
                catalog, etag = editor_publish(event, headers, store)
                return response(200, {"revision": catalog["revision"], "articles": len(catalog["articles"]), "publishedAt": catalog["publishedAt"]}, etag, source_revision, catalog["revision"])
            raise CatalogError("Route not found.", 404)
        asset = re.fullmatch(r"/v1/assets/([0-9a-f]{64})", path)
        if method == "GET" and asset:
            if event.get("rawQueryString"):
                raise CatalogError("Asset routes do not accept query parameters.", 400)
            stored = getattr(store, "get_key", lambda _: None)("assets/" + asset[1] + ".png")
            if stored is None:
                raise CatalogError("Illustration not found.", 404)
            result = response(200, etag=stored[1], source_revision=source_revision, cache="public, max-age=31536000, immutable")
            result.update(body=base64.b64encode(stored[0]).decode("ascii"), isBase64Encoded=True)
            result["headers"]["content-type"] = "image/png"
            return result
        manifest_revision = re.fullmatch(r"/v1/illustrations/([A-Za-z0-9][A-Za-z0-9._-]{0,95})", path)
        if method == "GET" and manifest_revision:
            if event.get("rawQueryString"):
                raise CatalogError("Illustrations do not accept query parameters.", 400)
            read = getattr(store, "get_key", lambda _: None)
            historical = read("revisions/" + manifest_revision[1] + ".json")
            if historical is None:
                raise CatalogError("Publication not found.", 404)
            value = illustrations(store, validate_catalog(decode_json(historical[0])))
            etag = '"' + hashlib.sha256(canonical(value)).hexdigest() + '"'
            return response(200, value, etag, source_revision, manifest_revision[1], cache="public, max-age=31536000, immutable")
        if method == "PUT" and path == "/v1/publication":
            iam = event.get("requestContext", {}).get("authorizer", {}).get("iam", {})
            if not iam.get("userArn"):
                raise CatalogError("Publishing requires AWS IAM authorization.", 403)
            if not conditional_writes:
                raise CatalogError("The storage SDK needs conditional-write support before publishing.", 503)
            expected, create = headers.get("if-match"), headers.get("if-none-match") == "*"
            if bool(expected) == create or (expected and not ETAG.fullmatch(expected)) or ("if-none-match" in headers and not create):
                raise CatalogError("Send the current quoted ETag in If-Match, or If-None-Match: * for the first publication.", 428)
            if headers.get("content-type", "").split(";")[0].strip().casefold() != "application/json":
                raise CatalogError("Publish an application/json catalog.", 415)
            raw = event.get("body", "")
            if not isinstance(raw, str) or len(raw) > MAX_BYTES * 2:
                raise CatalogError("The catalog exceeds the 4 MB publication limit.", 413)
            try:
                data = base64.b64decode(raw, validate=True) if event.get("isBase64Encoded") else raw.encode("utf-8")
            except (ValueError, UnicodeError) as error:
                raise CatalogError("Invalid publication body.") from error
            catalog = validate_catalog(decode_json(data))
            etag = store.publish(catalog, expected, create)
            return response(200, {"revision": catalog["revision"], "articles": len(catalog["articles"]), "publishedAt": catalog["publishedAt"]}, etag, source_revision, catalog["revision"])
        regional = (path in {"/v2/catalog", "/v2/articles", "/v2/illustrations"}
                    or re.fullmatch(r"/v2/articles/[a-z0-9]+(?:-[a-z0-9]+)*", path)
                    or re.fullmatch(r"/v2/illustrations/[A-Za-z0-9][A-Za-z0-9._-]{0,95}", path))
        if method != "GET" or not regional and path not in {"/health", "/v1/catalog", "/v1/articles", "/v1/illustrations"} and not re.fullmatch(r"/v1/articles/[a-z0-9]+(?:-[a-z0-9]+)*", path):
            raise CatalogError("Route not found.", 404)
        current = store.get()
        if path == "/health":
            catalog = validate_catalog(decode_json(current[0])) if current else None
            return response(200, {"status": "ok", "sourceRevision": source_revision,
                "published": catalog is not None, "catalogRevision": catalog["revision"] if catalog else None,
                "conditionalWritesSupported": conditional_writes, "personalActivityStored": False}, source_revision=source_revision)
        if current is None:
            raise CatalogError("The guide library has not been published yet.", 503)
        catalog = validate_catalog(decode_json(current[0]))
        if regional:
            return regional_read(event, path, catalog, store, headers, source_revision)
        if path == "/v1/catalog":
            if event.get("rawQueryString"):
                raise CatalogError("The full catalog does not accept search parameters.", 400)
            value, etag = catalog, current[1]
        elif path == "/v1/illustrations":
            if event.get("rawQueryString"):
                raise CatalogError("Illustrations do not accept query parameters.", 400)
            value = illustrations(store, catalog)
            etag = '"' + hashlib.sha256(canonical(value)).hexdigest() + '"'
        elif path == "/v1/articles":
            value = article_summaries(catalog, query_params(event))
            etag = '"' + hashlib.sha256(canonical(value)).hexdigest() + '"'
        else:
            if event.get("rawQueryString"):
                raise CatalogError("An article does not accept search parameters.", 400)
            article_id = path.rsplit("/", 1)[-1]
            value = next((article for article in catalog["articles"] if article["id"] == article_id), None)
            if value is None:
                raise CatalogError("Guide not found.", 404)
            etag = '"' + hashlib.sha256(canonical(value)).hexdigest() + '"'
        if cache_matches(headers.get("if-none-match", ""), etag):
            return response(304, etag=etag, source_revision=source_revision, content_revision=catalog["revision"],
                            cache="no-cache" if path == "/v1/illustrations" else "public, max-age=60, must-revalidate")
        return response(200, value, etag, source_revision, catalog["revision"],
                        cache="no-cache" if path == "/v1/illustrations" else "public, max-age=60, must-revalidate")
    except CatalogError as error:
        return response(error.status, {"error": str(error)}, source_revision=source_revision)


_store = None
_conditional_writes = False


def main(event, context):
    global _store, _conditional_writes
    revision = os.environ.get("SOURCE_REVISION", "unknown")
    try:
        if _store is None:
            import boto3
            from botocore.config import Config
            client = boto3.client("s3", config=Config(connect_timeout=3, read_timeout=5,
                retries={"total_max_attempts": 2, "mode": "standard"}))
            members = client.meta.service_model.operation_model("PutObject").input_shape.members
            _conditional_writes = {"IfMatch", "IfNoneMatch"}.issubset(members)
            _store = S3CatalogStore(client, os.environ["CATALOG_BUCKET"])
        return handle(event, _store, revision, _conditional_writes, os.environ.get("EDITOR_KEY_SHA256", ""))
    except Exception as error:
        # Log the exception type only. Never log request URLs, bodies, IAM credentials,
        # search text, catalog text, personal app activity, or provider exception data.
        logging.error("Catalog service unavailable (%s)", type(error).__name__)
        return response(503, {"error": "The library is temporarily unavailable. Saved guides remain on your device."}, source_revision=revision)
