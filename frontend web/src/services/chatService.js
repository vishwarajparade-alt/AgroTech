import apiClient, { mockResponse } from './api.js'
import { getCurrentWeather, getForecast } from './weatherService.js'

export async function transcribeVoice(blob, language = 'auto') {
  const form = new FormData()
  const extension = blob.type.includes('mp4') ? 'mp4' : blob.type.includes('ogg') ? 'ogg' : blob.type.includes('wav') ? 'wav' : 'webm'
  form.append('file', blob, `recording.${extension}`)
  form.append('language', language)
  // Do not set multipart Content-Type manually. Axios adds the required boundary;
  // a missing boundary causes Brave/Safari recordings to reach FastAPI as no file.
  const response = await apiClient.post('/api/voice/transcribe', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 95000,
  })
  return response.data
}

export async function getVoiceStatus() {
  const response = await apiClient.get('/api/voice/status', { timeout: 5000 })
  return response.data
}

/**
 * Check backend LLM and Ollama status
 */
export async function getChatEngineStatus() {
  try {
    const res = await apiClient.get('/api/chat/status', { timeout: 4000 })
    return res.data
  } catch (err) {
    return {
      ollama: { available: false, default_model: 'llama3.1:8b', models: [] },
      gemini: { configured: false },
      huggingface: { configured: false },
      active_primary_llm: 'offline_rule_engine',
    }
  }
}

/**
 * Sends message to FastAPI backend (/api/chat) with Ollama LLM, Gemini, Hugging Face,
 * or fallback agronomic intent engine.
 */
export async function sendMessage(message, farmer = null, selectedModel = null, language = null, history = []) {
  let weather = null
  try {
    if (/weather|rain|forecast|climate|हवामान|पाऊस|मौसम|बारिश/i.test(message)) {
      try {
        const [current, forecast] = await Promise.all([getCurrentWeather(farmer), getForecast(farmer)])
        weather = { ...current, forecast }
      } catch {
        // Keep chat available if the profile has no location or the forecast is offline.
      }
    }
    const res = await apiClient.post('/api/chat', {
      message,
      language: language || farmer?.language || 'English',
      history: history.slice(-10),
      model: selectedModel || undefined,
      farmer: farmer ? {
        state: farmer.state,
        district: farmer.district,
        village: farmer.village,
        farmArea: farmer.farmArea,
        soilType: farmer.soilType,
        waterAvailability: farmer.waterAvailability || farmer.water,
        currentCrop: farmer.currentCrop,
        season: farmer.season,
        language: farmer.language,
      } : null,
      weather,
    }, { timeout: 50000 })
    return res.data
  } catch (error) {
    console.warn('Backend chat unreachable, utilizing local intent engine:', error)
    const text = message.toLowerCase()

    let type = 'text'
    const lang = language || farmer?.language || 'English'
    let content = lang === 'Marathi'
      ? 'पीक नियोजन, कीड-रोग, माती, सिंचन, कापणी, खर्च आणि योजनांबद्दल मी मदत करू शकतो. पीक, गाव किंवा जिल्हा आणि पिकाची अवस्था सांगा.'
      : lang === 'Hindi'
        ? 'मैं फसल योजना, कीट-रोग, मिट्टी, सिंचाई, कटाई, खेती के खर्च और योजनाओं में मदद कर सकता हूँ। फसल, गाँव या ज़िला और फसल की अवस्था बताइए।'
        : 'I can help with crop planning, plant health, soil, irrigation, harvest, budgets, and schemes. Tell me your crop, location, and crop stage so I can tailor the guidance.'

    if (/weather|rain|forecast|climate|हवामान|पाऊस|मौसम|बारिश/.test(text)) {
      type = 'weather'
      const today = weather?.forecast?.[0]
      content = weather
        ? lang === 'Marathi'
          ? `${weather.location}: ${weather.condition}, सध्या ${weather.temperature}°C, आर्द्रता ${weather.humidity}%, वारा ${weather.wind} किमी/तास. आज पावसाची शक्यता ${today?.rain ?? '—'}%. शेतात काम करण्यापूर्वी हवामान पुन्हा तपासा.`
          : lang === 'Hindi'
            ? `${weather.location}: ${weather.condition}, अभी ${weather.temperature}°C, नमी ${weather.humidity}%, हवा ${weather.wind} किमी/घंटा। आज बारिश की संभावना ${today?.rain ?? '—'}% है। खेत में काम से पहले मौसम फिर जाँचें।`
            : `For ${weather.location}: ${weather.condition}, ${weather.temperature}°C now, feels like ${weather.feelsLike}°C, humidity ${weather.humidity}%, wind ${weather.wind} km/h. Today's rain probability is ${today?.rain ?? '—'}%, with a high of ${today?.temp ?? '—'}°C. Forecast from ${weather.source}.`
        : lang === 'Marathi' ? 'तुमच्या प्रोफाइलमधील गाव आणि जिल्हा तपासा. स्थानिक हवामान मिळाले नाही; स्थान अद्ययावत करून पुन्हा विचारा.'
          : lang === 'Hindi' ? 'अपनी प्रोफ़ाइल में गाँव और ज़िला जाँचें। स्थानीय मौसम नहीं मिला; स्थान अपडेट करके दोबारा पूछें।'
            : 'I could not load weather for your saved farm location. Check your village and district in your profile, then try again.'
    } else if (/disease|leaf|infection|pest|blight|रोग|किड|पान|बीमारी|कीड़ा/.test(text)) {
      type = 'disease'
      content = lang === 'Marathi' ? 'पीक, लक्षणे कधी सुरू झाली, अलीकडील हवामान आणि पानाचा स्पष्ट फोटो पाठवा. कारण समजेपर्यंत फवारणी करू नका.' : lang === 'Hindi' ? 'फसल, लक्षण कब शुरू हुए, हाल का मौसम और पत्ती की साफ़ फोटो भेजें। कारण समझ आने तक छिड़काव न करें।' : 'Please share the crop, symptoms, when they started, recent weather, and a clear leaf photo. Avoid spraying until the cause is clearer.'
    } else if (/crop|recommend|sow|plant|पिक|लागवड|फसल|बुवाई/.test(text)) {
      type = 'crop'
      content = lang === 'Marathi' ? 'पीक निवड पेरणीचा काळ, माती, पाणी आणि बाजारपेठेवर ठरते. जिल्हा, मातीचा प्रकार, पेरणीची तारीख आणि पाण्याची उपलब्धता सांगा.' : lang === 'Hindi' ? 'फसल का चुनाव बुवाई के समय, मिट्टी, पानी और बाज़ार पर निर्भर करता है। ज़िला, मिट्टी, बुवाई की तारीख और पानी की उपलब्धता बताइए।' : 'Crop choice depends on sowing window, soil, water, and market access. Share your district, soil type or test, planned sowing date, and water availability.'
    } else if (/price|market|sell|mandi|बाजार|भाव|दाम|मंडी/.test(text)) {
      type = 'market'
      content = lang === 'Marathi' ? 'येथे थेट बाजारभाव उपलब्ध नाहीत, त्यामुळे अंदाज सांगणार नाही. पीक, गुणवत्ता, प्रमाण आणि जवळची बाजारपेठ सांगा; खर्च वजा करून मिळणाऱ्या रकमेची तुलना करू.' : lang === 'Hindi' ? 'यहाँ ताज़ा मंडी भाव उपलब्ध नहीं हैं, इसलिए अनुमान नहीं दूँगा। फसल, गुणवत्ता, मात्रा और पास की मंडी बताइए; खर्च के बाद मिलने वाली रकम की तुलना करूँगा।' : 'Live mandi prices are not connected here, so I won’t guess a rate. Share your crop, grade, quantity, and nearest market; I can help compare net proceeds.'
    } else if (/score|success/.test(text)) {
      type = 'score'
      content = lang === 'Marathi' ? 'डॅशबोर्डवरील पीक यश गुणांक आणि त्याचे तपशील पाहण्यासाठी Crop Success पान उघडा.' : lang === 'Hindi' ? 'डैशबोर्ड पर फसल सफलता स्कोर और उसका विवरण देखने के लिए Crop Success पेज खोलें।' : 'I can explain your Crop Success Score from the dashboard. Open the Crop Success page for the latest score and breakdown.'
    } else if (/budget|cost|expense|profit|खर्च|नफा|बजट|मुनाफा/.test(text)) {
      type = 'text'
      content = lang === 'Marathi' ? 'पीक क्षेत्र, बियाणे व इतर खर्च, मजुरी, अपेक्षित उत्पादन आणि विक्रीभाव पाठवा. मी एकूण खर्च, समतोल भाव आणि अंदाजे नफा मोजतो.' : lang === 'Hindi' ? 'फसल का रकबा, बीज व अन्य खर्च, मज़दूरी, अनुमानित उपज और बिक्री भाव भेजें। मैं कुल लागत, लागत-वसूली भाव और अनुमानित मुनाफ़ा निकालूँगा।' : 'Send your crop area, input and labour costs, expected yield, and likely selling price. I’ll calculate total cost, break-even price, and estimated profit.'
    } else if (/scheme|subsidy|government|loan|योजना|अनुदान|सब्सिडी|कर्ज/.test(text)) {
      type = 'text'
      content = lang === 'Marathi' ? 'पात्रता व शेवटच्या तारखा ठिकाण आणि हंगामानुसार बदलतात. राज्य, जिल्हा, जमीनधारणा वर्ग आणि हवी असलेली मदत सांगा. सध्याची माहिती सरकारी पोर्टलवर तपासा.' : lang === 'Hindi' ? 'पात्रता और तारीख स्थान व मौसम के अनुसार बदलती है। राज्य, ज़िला, भूमि श्रेणी और ज़रूरी सहायता बताइए। मौजूदा जानकारी सरकारी पोर्टल से जाँचें।' : 'Eligibility and deadlines vary by location and season. Tell me your state, district, landholding category, and the support you need; verify current details with the official portal or local agriculture office.'
    }

    const res = await mockResponse({ type, content, source: 'offline', model: 'expert-engine' }, 700)
    return res.data
  }
}
