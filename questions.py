"""9. sınıf seviyesinde su soruları.

`correct` seçeneğin dizinidir (0-3). Doğru cevap oylama bitmeden
istemcilere gönderilmez; sunucu yalnızca soru metnini ve seçenekleri yollar.
"""

EPA_DO = "https://www.epa.gov/caddis/dissolved-oxygen"

QUESTIONS = [
    {
        "id": 1, "topic": "Yüzey gerilimi",
        "text": "Su böceği (su örümceği) göletin yüzeyinde batmadan nasıl yürüyebilir?",
        "options": ["Vücudu sudan daha yoğun olduğu için",
                    "Suyun yüzey gerilimi ince bir zar gibi onu taşıdığı için",
                    "Su yüzeyinde sürekli yüzme hareketi yaptığı için",
                    "Suyun kaldırma kuvveti yüzeyde sıfır olduğu için"],
        "correct": 1,
        "explanation": "Yüzeydeki su molekülleri birbirini hidrojen bağlarıyla içe doğru çeker. "
                       "Bu yüzey gerilimi, hafif ve su itici bacaklı böceği taşıyacak kadar güçlüdür.",
    },
    {
        "id": 2, "topic": "Yüzey gerilimi",
        "text": "Suyun yüzey geriliminin yüksek olmasının temel nedeni nedir?",
        "options": ["Su molekülleri arasındaki hidrojen bağları",
                    "Suyun renksiz olması",
                    "Suyun içinde çözünmüş tuzlar",
                    "Suyun düşük kaynama noktası"],
        "correct": 0,
        "explanation": "Polar su molekülleri birbirine hidrojen bağlarıyla tutunur (kohezyon). "
                       "Yüzeyde bu çekim tek yönlü kaldığı için yüzey gergin bir zar gibi davranır.",
    },
    {
        "id": 3, "topic": "Yüzey gerilimi",
        "text": "Gölete deterjanlı su karışırsa su böcekleri batmaya başlar. Neden?",
        "options": ["Deterjan suyu ısıtır",
                    "Deterjan suyun yoğunluğunu çok artırır",
                    "Deterjan yüzey gerilimini azaltır",
                    "Deterjan böceklerin bacaklarını ağırlaştırır"],
        "correct": 2,
        "explanation": "Deterjan molekülleri su molekülleri arasındaki çekimi zayıflatır. "
                       "Yüzey gerilimi düşünce yüzey böceği taşıyamaz.",
    },
    {
        "id": 4, "topic": "Kohezyon ve adezyon",
        "text": "Su moleküllerinin birbirini çekmesine ne ad verilir?",
        "options": ["Adezyon", "Kohezyon", "Difüzyon", "Buharlaşma"],
        "correct": 1,
        "explanation": "Aynı tür moleküller arasındaki çekim kohezyondur. "
                       "Su damlalarının yuvarlak olması ve yüzey gerilimi kohezyon sayesindedir.",
    },
    {
        "id": 5, "topic": "Kohezyon ve adezyon",
        "text": "Suyun bitkideki ksilem borularının çeperine tutunmasını sağlayan çekim hangisidir?",
        "options": ["Kohezyon", "Yoğunlaşma", "Adezyon", "Erime"],
        "correct": 2,
        "explanation": "Farklı maddeler arasındaki çekim adezyondur. Su, ksilem çeperine adezyonla "
                       "tutunur ve yer çekimine karşı yükselmesi kolaylaşır.",
    },
    {
        "id": 6, "topic": "Bitkide su taşınması",
        "text": "Yapraklarda terlemeyle su kaybedilince kökteki su yukarı çekilir. "
                "Su sütununun kopmadan yükselmesini en iyi hangisi açıklar?",
        "options": ["Kohezyon ve adezyonun birlikte çalışması",
                    "Suyun buz gibi katılaşması",
                    "Kökün suyu pompa gibi itmesi tek başına",
                    "Suyun yoğunluğunun yaprakta artması"],
        "correct": 0,
        "explanation": "Terleme yaprakta çekim oluşturur. Kohezyon molekülleri zincir gibi bir arada tutar, "
                       "adezyon da suyu ksilem çeperine bağlar; böylece su sütunu kopmadan yükselir.",
    },
    {
        "id": 7, "topic": "Kohezyon ve adezyon",
        "text": "İnce bir cam boruyu suya batırınca su boruda dış seviyeden yükseğe çıkar. Buna ne denir?",
        "options": ["Kılcallık", "Kaynama", "Süblimleşme", "Çökelme"],
        "correct": 0,
        "explanation": "Kılcallıkta su cam çeperine adezyonla tutunur, kohezyonla diğer molekülleri de peşinden "
                       "çeker. Bitkilerde ve toprakta su hareketinde önemlidir.",
    },
    {
        "id": 8, "topic": "Buzun düşük yoğunluğu",
        "text": "Kışın göletin yüzeyi donar ama buz dibe çökmez. Neden?",
        "options": ["Buzun yoğunluğu sıvı sudan daha düşüktür",
                    "Buz sudan daha ağırdır ama rüzgâr tutar",
                    "Buzun içinde hava kabarcığı olmadığı için",
                    "Soğuk su her zaman yukarı çıkar"],
        "correct": 0,
        "explanation": "Donarken su molekülleri hidrojen bağlarıyla daha açık bir kafes yapısı kurar. "
                       "Aynı kütle daha büyük hacim kaplar, yani buzun yoğunluğu düşer ve yüzer.",
    },
    {
        "id": 9, "topic": "Buzun düşük yoğunluğu",
        "text": "Gölet yüzeyi buzla kaplandığında balıklar nasıl hayatta kalabilir?",
        "options": ["Buz suyun tamamını dondurur, balıklar kış uykusuna yatar",
                    "Buz tabakası yalıtım yapar, altındaki su sıvı kalır",
                    "Balıklar buzun üzerine çıkar",
                    "Buz suyu ısıtır"],
        "correct": 1,
        "explanation": "Yüzeydeki buz alttaki suyu soğuk havadan yalıtır. Dipte yaklaşık 4 °C'deki "
                       "en yoğun su sıvı kalır ve canlılar orada yaşamaya devam eder.",
    },
    {
        "id": 10, "topic": "Çözücülük",
        "text": "Suyun birçok maddeyi çözebilmesinin (iyi bir çözücü olmasının) nedeni nedir?",
        "options": ["Su molekülünün polar olması",
                    "Suyun renksiz olması",
                    "Suyun kolay buharlaşması",
                    "Suyun hiç yükü olmaması"],
        "correct": 0,
        "explanation": "Su molekülünün kısmi artı ve eksi uçları vardır. Bu uçlar iyonları ve polar "
                       "molekülleri sarar, böylece tuz ve şeker gibi maddeler suda çözünür.",
    },
    {
        "id": 11, "topic": "Çözücülük",
        "text": "Tuz suda kolayca çözünür, fakat yağ çözünmez. Bunun en iyi açıklaması hangisidir?",
        "options": ["Yağ sudan daha yoğundur",
                    "Yağ apolardır, su ise polardır",
                    "Tuz sudan daha hafiftir",
                    "Yağ suyu dondurur"],
        "correct": 1,
        "explanation": "\"Benzer benzeri çözer.\" Polar su, iyonik ve polar maddeleri çözer; "
                       "apolar yağ molekülleriyle güçlü etkileşim kuramaz.",
    },
    {
        "id": 12, "topic": "Isı kapasitesi",
        "text": "Güneşli bir günde göletin yanındaki kayalar çok ısınır ama gölet suyu yavaş ısınır. Neden?",
        "options": ["Suyun ısı kapasitesi yüksektir",
                    "Su güneş ışığını hiç almaz",
                    "Suyun ısı kapasitesi düşüktür",
                    "Kayalar suyu soğutur"],
        "correct": 0,
        "explanation": "Suyun sıcaklığını 1 °C artırmak için çok enerji gerekir; çünkü enerjinin bir kısmı "
                       "hidrojen bağlarını etkilemeye harcanır. Bu, göletteki canlılar için sıcaklığı dengeler.",
    },
    {
        "id": 13, "topic": "Isı kapasitesi",
        "text": "Deniz ve göl kenarındaki yerlerde gece-gündüz sıcaklık farkı daha az olur. Bu hangi özellikle ilgilidir?",
        "options": ["Suyun yüksek ısı kapasitesi",
                    "Buzun düşük yoğunluğu",
                    "Suyun yüzey gerilimi",
                    "Suyun renksiz olması"],
        "correct": 0,
        "explanation": "Su gündüz çok ısı depolar, gece yavaş verir. Bu yüzden büyük su kütleleri "
                       "çevresinin iklimini ılımanlaştırır.",
    },
    {
        "id": 14, "topic": "Gölette oksijen (kuraklık)",
        "text": "Uzun bir kuraklıkta gölet sığlaşır ve suyu ısınır. Çözünmüş oksijen nasıl değişir?",
        "options": ["Artar, çünkü sıcak su daha çok gaz çözer",
                    "Azalır, çünkü sıcak su daha az oksijen çözer ve akış azalır",
                    "Hiç değişmez",
                    "Sadece gece artar"],
        "correct": 1,
        "explanation": "Gazların suda çözünürlüğü sıcaklık arttıkça azalır. Kuraklıkta su ısınır, "
                       "akış ve karışma azalır; canlıların solunumu sürdüğü için çözünmüş oksijen düşebilir.",
        "source": EPA_DO,
    },
    {
        "id": 15, "topic": "Gölette oksijen (aşırı yağış)",
        "text": "Aşırı yağış gölete gübreli toprak taşır, algler hızla çoğalıp sonra ölür. Sonuç ne olur?",
        "options": ["Oksijen artar, çünkü ölü algler oksijen üretir",
                    "Ölü algleri ayrıştıran bakteriler oksijen tüketir, oksijen azalır",
                    "Su donar",
                    "Suyun tuzluluğu sıfırlanır"],
        "correct": 1,
        "explanation": "Fazla besin (azot, fosfor) alg patlamasına yol açar. Algler ölünce ayrıştırıcıların "
                       "solunumu çok oksijen harcar ve balıklar oksijensiz kalabilir.",
        "source": EPA_DO,
    },
    {
        "id": 16, "topic": "Gölette oksijen (aşırı yağış)",
        "text": "Sel suyu gölete çamur taşıyıp suyu bulandırdı. Bu durum su bitkilerinin oksijen üretimini nasıl etkiler?",
        "options": ["Artırır, çünkü çamur bitkileri besler",
                    "Azaltır, çünkü bulanıklık ışığı keser ve fotosentez azalır",
                    "Etkilemez",
                    "Bitkiler oksijen yerine buz üretir"],
        "correct": 1,
        "explanation": "Bulanık suda ışık derine ulaşamaz. Su bitkileri ve algler daha az fotosentez yapar, "
                       "bu da suya katılan oksijeni azaltır.",
        "source": EPA_DO,
    },
    {
        "id": 17, "topic": "Gölette oksijen",
        "text": "Göletteki çözünmüş oksijen genellikle gece sabaha karşı en düşük seviyededir. Neden?",
        "options": ["Gece fotosentez durur ama solunum devam eder",
                    "Gece su ısınır",
                    "Gece balıklar oksijen üretir",
                    "Ay ışığı oksijeni yok eder"],
        "correct": 0,
        "explanation": "Gündüz fotosentez oksijen ekler. Gece ışık olmadığından fotosentez durur, "
                       "bitkiler, hayvanlar ve bakteriler ise oksijen tüketmeye devam eder.",
        "source": EPA_DO,
    },
    {
        "id": 18, "topic": "Gölette oksijen",
        "text": "Sıcak bir yaz sabahı balıkların ağızlarını su yüzeyine çıkarıp hava yuttuğunu görüyorsun. Bu neyin işareti olabilir?",
        "options": ["Suda çözünmüş oksijenin azaldığının",
                    "Suyun çok soğuduğunun",
                    "Suyun yüzey geriliminin arttığının",
                    "Balıkların çok iyi beslendiğinin"],
        "correct": 0,
        "explanation": "Çözünmüş oksijen düşünce balıklar havayla temas eden, oksijeni biraz daha yüksek "
                       "olan yüzey suyuna yönelir. Bu durum uzun sürerse balık ölümleri görülebilir.",
        "source": EPA_DO,
    },
    {
        "id": 19, "topic": "Isı kapasitesi",
        "text": "Terlediğimizde vücudumuz serinler. Bu, suyun hangi özelliğiyle ilgilidir?",
        "options": ["Buharlaşırken çok ısı alması",
                    "Donarken genleşmesi",
                    "Polar olmaması",
                    "Yüzey geriliminin olmaması"],
        "correct": 0,
        "explanation": "Suyun buharlaşması için hidrojen bağlarının kopması gerekir; bu çok enerji ister. "
                       "Ter buharlaşırken deriden ısı alır ve bizi serinletir.",
    },
]
