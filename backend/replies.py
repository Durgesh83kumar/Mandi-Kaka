QUESTIONS = {
    "awadhi": {
        "needs_crop": "बताइए, कउन फसल का भाव देखैं?",
        "needs_quantity": "भइया, केतना क्विंटल {crop} बेचै का है आपके?",
        "needs_location": "अच्छा, आप कउने गाँव से चलिहैं?",
        "clarify_sale": "आप ई पूछत हैं का, कि कउने मंडी मा बेचैं?",
        "conversation": "राम-राम! बताइए, कउन फसल का भाव देखैं?",
        "redirect": "हम मंडी अउर फसल बेचै में मदद कर सकित हैं। बताइए, कउन फसल का भाव देखैं?",
    },
    "bhojpuri": {
        "needs_crop": "बताईं, कवन फसल के भाव देखीं?",
        "needs_quantity": "रउआ लगे केतना क्विंटल {crop} बा?",
        "needs_location": "भइया, रउआ कवन जगह से चलब?",
        "clarify_sale": "भइया, रउआ पूछत बानी कि कवन मंडी में बेचीं?",
        "conversation": "राम-राम! बताईं, कवन फसल के भाव देखीं?",
        "redirect": "हम मंडी आ फसल बेचे में मदद कर सकेनी। बताईं, कवन फसल के भाव देखीं?",
    },
    "hindi": {
        "needs_crop": "बताइए, किस फसल के भाव देखने हैं?",
        "needs_quantity": "आपके पास कितने क्विंटल {crop} है?",
        "needs_location": "भैया, आप किस जगह से चलेंगे?",
        "clarify_sale": "भैया, आप पूछ रहे हैं कि किस मंडी में बेचें?",
        "conversation": "राम-राम! बताइए, किस फसल के भाव देखने हैं?",
        "redirect": "मैं मंडी के भाव और फसल बेचने में मदद कर सकता हूँ। किस फसल के भाव देखें?",
    },
}

MESSAGES = {
    "needs_clearer_location": "इस नाम की जगह मिल नहीं रही। जिला या पिन कोड बताएँगे?",
    "outside_lucknow_pilot": "अभी लखनऊ और आसपास की मंडियाँ देख सकते हैं। क्या उसी इलाके की कोई जगह बताएँगे?",
    "routing_unavailable": "अभी मंडी का रास्ता नहीं मिल पाया। थोड़ी देर में फिर देख लेते हैं।",
    "unsupported_crop": "अभी आलू, गेहूँ, टमाटर, साधारण धान और प्याज़ के भाव देख सकते हैं। इनमें किसका भाव देखें?",
    "no_recent_prices": "अभी पास की मंडियों का हाल का भाव नहीं मिला। थोड़ा रुककर फिर देख लेते हैं।",
    "tie": "इनमें दो मंडियों में किराया काटकर बराबर रकम बचेगी।",
    "cost_exceeds_proceeds": "इन विकल्पों में किराया काटने पर बिक्री से कोई रकम नहीं बचेगी।",
    "invalid_details": "आपकी बात पूरी तरह समझ नहीं आई। एक बार फिर बता दीजिए।",
}


# Dialect versions of MESSAGES. Hindi uses MESSAGES as written.
LOCAL_MESSAGES = {
    "awadhi": {
        "needs_clearer_location": "ई नाम कै जगह नाहीं मिलत है। जिला या पिन कोड बताय देव।",
        "outside_lucknow_pilot": "अबहिन लखनऊ अउर आसपास कै मंडी देख सकित हैं। वही इलाका कै कउनो जगह बताय देव।",
        "routing_unavailable": "अबहिन मंडी कै रस्ता नाहीं मिल पावा। तनी देर मा फिर देखित हैं।",
        "unsupported_crop": "अबहिन आलू, गोहूँ, टमाटर, साधारण धान अउर पियाज कै भाव देख सकित हैं। इनमा से केकर देखी?",
        "no_recent_prices": "अबहिन लगे कै मंडिन कै नवा भाव नाहीं मिला। तनी रुक के फिर देखित हैं।",
        "tie": "दुइ मंडिन मा किराया काट के बरोबर पइसा बची।",
        "cost_exceeds_proceeds": "ई मंडिन मा तौ किराया काटे के बाद कुछू न बची।",
        "invalid_details": "आपकै बात ठीक से समझ नाहीं आई। एक दाईं फिर बताय देव।",
    },
    "bhojpuri": {
        "needs_clearer_location": "ई नाम के जगह नइखे मिलत। जिला भा पिन कोड बताईं।",
        "outside_lucknow_pilot": "अभी लखनऊ आ आसपास के मंडी देख सकीले। ओही इलाका के कवनो जगह बताईं।",
        "routing_unavailable": "अभी मंडी के रास्ता ना मिल पावल। तनी देर में फेर देखल जाई।",
        "unsupported_crop": "अभी आलू, गेहूँ, टमाटर, साधारण धान आ पियाज के भाव देख सकीले। एह में से केकर देखीं?",
        "no_recent_prices": "अभी नजदीक के मंडी के नया भाव ना मिलल। तनी रुक के फेर देखल जाई।",
        "tie": "दू गो मंडी में भाड़ा काट के बरोबर पइसा बची।",
        "cost_exceeds_proceeds": "एह मंडी सब में भाड़ा काटला के बाद कुछ ना बची।",
        "invalid_details": "रउआ बात ठीक से समझ ना आइल। एक बेर फेर बताईं।",
    },
}


def amount(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def say(result, language, intent):
    status = result["status"]
    messages = {**MESSAGES, **LOCAL_MESSAGES.get(language, {})}
    answer = QUESTIONS[language].get(status) or messages.get(status)
    if status == "needs_quantity":
        return answer.format(crop=result["crop"])
    if status == "prices_only":
        quotes = [f"{row['mandi']} में {amount(row['price'])} रुपये" for row in result["rows"][:2]]
        pair = (" आ " if language == "bhojpuri" else " अउर " if language == "awadhi" else " और ").join(quotes)
        answer = {
            "awadhi": f"भइया, {result['crop']} का भाव {pair} क्विंटल रहा।",
            "bhojpuri": f"रिपोर्ट में प्रति क्विंटल {pair} बा।",
            "hindi": f"रिपोर्ट में प्रति क्विंटल {pair} है।",
        }[language]
    elif status == "best_if_selling":
        mandi = result["best_mandi"]
        other = result["runner_up_mandi"]
        extra = amount(result["advantage_inr"])
        answer = {
            "awadhi": f"अगर अबहिन बेचैं, तौ {mandi} में किराया काट के {other} से {extra} रुपये ज़्यादा बचिहैं।",
            "bhojpuri": f"अगर अबहीं बेचीं त {mandi} में भाड़ा काट के {other} से {extra} रुपया जादे बची।",
            "hindi": f"अगर अभी बेचें, तो {mandi} में किराया काटकर {other} से {extra} रुपये ज़्यादा बचेंगे।",
        }[language]
    elif status == "needs_freight":
        limit = result.get("break_even")
        if limit:
            high, near = limit['higher_price_mandi'], limit['near_mandi']
            extra = amount(limit['extra_freight_threshold_inr'])
            answer = {
                "awadhi": f"अगर {high} कै किराया {near} से {extra} रुपया से कम जादा लागै, तौ {high} मा जादा बची।",
                "bhojpuri": f"अगर {high} के भाड़ा {near} से {extra} रुपया से कम जादे लागे, त {high} में जादे बची।",
                "hindi": f"{high} में ज़्यादा बचेगा अगर वहाँ का किराया {near} से {extra} रुपये से कम महँगा हो।",
            }[language]
        else:
            answer = {"awadhi": "किराया काट के देखब कि कउने मंडी मा जादा बची।",
                      "bhojpuri": "भाड़ा काट के देखल जाई कि कवना मंडी में जादे बची।",
                      "hindi": "किराया घटाकर देखेंगे कि किस मंडी में ज़्यादा बचेगा।"}[language]
        missing = result['missing_freight'][0]
        answer += {"awadhi": f" {missing} तक कुल केतना किराया लागी?",
                   "bhojpuri": f" {missing} तक कुल केतना भाड़ा लागी?",
                   "hindi": f" {missing} तक कुल किराया कितना होगा?"}[language]
    elif status == "insufficient_comparable_prices":
        rows = result["rows"]
        highest = max(rows, key=lambda row: row["price"])
        if len(rows) >= 2 and any(row["price"] < highest["price"] for row in rows):
            answer = {"awadhi": f"पिछली दाईं {highest['mandi']} मा भाव ऊँचा रहा।",
                      "bhojpuri": f"पिछला बेर {highest['mandi']} में भाव ऊँच रहे।",
                      "hindi": f"पिछली बार {highest['mandi']} में भाव ऊँचा रहा।"}[language]
        else:
            answer = {"awadhi": "अबहिन मंडी चुनै भर कै नवा भाव नाहीं मिला।",
                      "bhojpuri": "अभी मंडी चुने लायक नया भाव ना मिलल।",
                      "hindi": "अभी मंडी चुनने भर का ताज़ा भाव नहीं मिला।"}[language]
        answer += {"awadhi": " लदाई से पहिले आज का भाव पूछ लीन्हेव।",
                   "bhojpuri": " लादे से पहिले आज के भाव पूछ लीं।",
                   "hindi": " माल भेजने से पहले आज का भाव पूछ लीजिए।"}[language]

    if answer is None:
        answer = messages["invalid_details"]
    age = result.get("age_days")
    if age is not None:
        if age == 0:
            answer += {"awadhi": " भाव आज का अहै।", "bhojpuri": " ई आज के भाव बा।",
                       "hindi": " रिपोर्ट आज की है।"}[language]
        else:
            answer += {"awadhi": f" ई भाव {age} दिन पुराना अहै।", "bhojpuri": f" ई भाव {age} दिन पुरान बा।",
                       "hindi": f" रिपोर्ट {age} दिन पुरानी है।"}[language]
    if intent == "wait" and status not in ("needs_crop", "needs_quantity", "needs_location"):
        answer += {
            "awadhi": " रुकै का फैसला करै लायक भरोसेमंद अंदाज़ा अबहिन नहीं अहै।",
            "bhojpuri": " रुके के फैसला खातिर अभी भरोसेमंद अंदाजा नइखे।",
            "hindi": " इंतज़ार का फैसला करने के लिए अभी भरोसेमंद पूर्वानुमान नहीं है।",
        }[language]
    return answer
