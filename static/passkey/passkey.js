/* Passkey (WebAuthn) — admin panelning login sahifasi va «Profil» sahifasi uchun umumiy yordamchi
   (docs/PASSKEY.md). Server JSON (base64url) ↔ brauzer (ArrayBuffer) o'girish, so'rov yuborish va
   brauzer xatolarini oddiy o'zbekcha matnga aylantirish. Tashqi kutubxona yo'q. */
(function (global) {
  "use strict";

  function b64uToBuf(value) {
    var s = String(value || "").replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) s += "=";
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }

  function bufToB64u(buf) {
    if (!buf) return null;
    var bytes = new Uint8Array(buf), bin = "";
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function supported() {
    return !!(global.PublicKeyCredential && global.navigator && navigator.credentials &&
              typeof navigator.credentials.create === "function" && typeof navigator.credentials.get === "function");
  }

  function conditionalAvailable() {
    try {
      if (!supported() || typeof PublicKeyCredential.isConditionalMediationAvailable !== "function") {
        return Promise.resolve(false);
      }
      return PublicKeyCredential.isConditionalMediationAvailable().catch(function () { return false; });
    } catch (e) { return Promise.resolve(false); }
  }

  function descriptors(list) {
    return (list || []).map(function (d) {
      var out = { type: d.type || "public-key", id: b64uToBuf(d.id) };
      if (d.transports && d.transports.length) out.transports = d.transports;
      return out;
    });
  }

  /* Server bergan JSON → navigator.credentials.create() parametri */
  function creationOptions(json) {
    var o = Object.assign({}, json);
    o.challenge = b64uToBuf(json.challenge);
    o.user = Object.assign({}, json.user, { id: b64uToBuf(json.user.id) });
    o.excludeCredentials = descriptors(json.excludeCredentials);
    delete o.hints;
    return o;
  }

  /* Server bergan JSON → navigator.credentials.get() parametri */
  function requestOptions(json) {
    var o = Object.assign({}, json);
    o.challenge = b64uToBuf(json.challenge);
    o.allowCredentials = descriptors(json.allowCredentials);
    delete o.hints;
    return o;
  }

  /* Brauzer qaytargan PublicKeyCredential → serverga JSON (WebAuthn L3 «JSON» ko'rinishi) */
  function credentialJSON(cred) {
    var r = cred.response, resp = { clientDataJSON: bufToB64u(r.clientDataJSON) };
    if (r.attestationObject) {
      resp.attestationObject = bufToB64u(r.attestationObject);
      try { if (typeof r.getTransports === "function") resp.transports = r.getTransports(); } catch (e) {}
    }
    if (r.authenticatorData) resp.authenticatorData = bufToB64u(r.authenticatorData);
    if (r.signature) resp.signature = bufToB64u(r.signature);
    if (r.userHandle && r.userHandle.byteLength) resp.userHandle = bufToB64u(r.userHandle);
    var ext = {};
    try { ext = cred.getClientExtensionResults() || {}; } catch (e) {}
    return {
      id: cred.id, rawId: bufToB64u(cred.rawId), type: cred.type,
      authenticatorAttachment: cred.authenticatorAttachment || null,
      clientExtensionResults: ext, response: resp
    };
  }

  /* JSON POST (cookie bilan). Natija: {ok, status, code, message, data} — xato bo'lsa ham otmaydi. */
  function post(url, body) {
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        var err = (data && data.error) || {};
        return {
          ok: res.ok && data && data.ok !== false, status: res.status, data: data || {},
          code: err.code || "", message: err.message || (data && (data.message || data.detail)) || ""
        };
      });
    }, function () {
      return { ok: false, status: 0, data: {}, code: "NETWORK",
               message: "Internet aloqasini tekshiring va qayta urinib ko'ring." };
    });
  }

  /* Brauzer (DOMException) xatosi → odam tushunadigan matn. `null` — jim o'tkaziladi (bekor qilingan so'rov). */
  function friendly(err, mode) {
    var name = (err && err.name) || "";
    if (name === "AbortError") return null;
    if (name === "NotAllowedError") {
      return mode === "register"
        ? "Passkey yaratilmadi: oyna yopildi yoki vaqt tugadi. Qayta urinib ko'ring."
        : "Passkey tanlanmadi yoki vaqt tugadi. Bu qurilmada passkey bo'lmasa — login va parol bilan kiring, " +
          "keyin «Profil» sahifasida passkey qo'shing.";
    }
    if (name === "InvalidStateError") return "Bu qurilmada sizning passkey'ingiz allaqachon bor.";
    if (name === "SecurityError") return "Bu manzilda passkey ishlamaydi. Saytni https:// orqali oching.";
    if (name === "NotSupportedError") return "Bu qurilma yoki brauzer passkey'ni qo'llamaydi.";
    if (name === "ConstraintError") return "Qurilmada ekran qulfi (PIN, barmoq izi yoki yuz) yoqilmagan — avval uni yoqing.";
    return "Passkey ishlamadi" + (name ? " (" + name + ")" : "") + ". Qayta urinib ko'ring.";
  }

  /* O'chirilgan / topilmagan passkey'ni qurilmaga bildirish (Chrome Signal API) — keyingi safar taklif qilinmasin */
  function forget(rpId, credentialId) {
    try {
      if (global.PublicKeyCredential && typeof PublicKeyCredential.signalUnknownCredential === "function" && rpId && credentialId) {
        PublicKeyCredential.signalUnknownCredential({ rpId: rpId, credentialId: credentialId }).catch(function () {});
      }
    } catch (e) {}
  }

  /* Qurilma nomi taklifi (foydalanuvchi o'zgartira oladi) */
  function deviceGuess() {
    var ua = (navigator.userAgent || "").toLowerCase();
    if (/iphone/.test(ua)) return "iPhone";
    if (/ipad/.test(ua)) return "iPad";
    if (/android/.test(ua)) return "Android telefon";
    if (/windows/.test(ua)) return "Windows kompyuter";
    if (/macintosh|mac os/.test(ua)) return (navigator.maxTouchPoints > 1) ? "iPad" : "Mac";
    if (/linux/.test(ua)) return "Linux kompyuter";
    return "Mening qurilmam";
  }

  global.MXPasskey = {
    supported: supported, conditionalAvailable: conditionalAvailable,
    creationOptions: creationOptions, requestOptions: requestOptions, credentialJSON: credentialJSON,
    post: post, friendly: friendly, forget: forget, deviceGuess: deviceGuess,
    b64uToBuf: b64uToBuf, bufToB64u: bufToB64u
  };
})(window);
