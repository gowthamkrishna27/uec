/**
 * UEC Auto-Mail Webhook for Google Apps Script (no 2FA / App Password required)
 *
 * Setup (2 minutes):
 * 1. Open https://script.google.com while signed in as uniteesportscommunity@gmail.com
 * 2. Click "New project", paste this entire script, and click Save.
 *    (Optional) Set WEBHOOK_SECRET below to match UEC_MAIL_WEBHOOK_SECRET in backend/.env.
 * 3. Click Deploy -> New deployment -> Select type: "Web app"
 *    - Execute as: "Me (uniteesportscommunity@gmail.com)"
 *    - Who has access: "Anyone"
 *    - Click Deploy, authorize Gmail permissions when prompted, and copy the Web app URL (/exec).
 * 4. Add to backend/.env:
 *    UEC_MAIL_WEBHOOK_URL=https://script.google.com/macros/s/.../exec
 */

var WEBHOOK_SECRET = ""; // Optional: set a secret string and match UEC_MAIL_WEBHOOK_SECRET

function doPost(e) {
  try {
    var raw = (e && e.postData && e.postData.contents) ? e.postData.contents : "{}";
    var data = JSON.parse(raw);

    if (WEBHOOK_SECRET && data.secret !== WEBHOOK_SECRET) {
      return ContentService
        .createTextOutput(JSON.stringify({ ok: false, error: "Unauthorized" }))
        .setMimeType(ContentService.MimeType.JSON);
    }

    var to = String(data.to || "").trim();
    var subject = String(data.subject || "UEC Tournament Notification").trim();
    var textBody = String(data.textBody || "");
    var htmlBody = String(data.htmlBody || "");
    var senderName = String(data.senderName || "Unite Esports Community (UEC)");

    if (!to) {
      return ContentService
        .createTextOutput(JSON.stringify({ ok: false, error: "Missing recipient email" }))
        .setMimeType(ContentService.MimeType.JSON);
    }

    var opts = { name: senderName };
    if (htmlBody) {
      opts.htmlBody = htmlBody;
    }

    MailApp.sendEmail(to, subject, textBody || "Your squad has been approved.", opts);

    return ContentService
      .createTextOutput(JSON.stringify({ ok: true, to: to }))
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService
      .createTextOutput(JSON.stringify({ ok: false, error: String(err) }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}
