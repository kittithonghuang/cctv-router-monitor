package com.cctv.monitor;

import android.annotation.SuppressLint;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.bottomnavigation.BottomNavigationView;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

public class MainActivity extends AppCompatActivity {

    private static final String PREFS = "cctv_mobile_prefs";
    private WebView webView;
    private ScrollView panelSettings;
    private TextView tvModeStatus;
    private Button btnToggleMode;
    private EditText etLanIp, etVpnIp, etPort;
    private BottomNavigationView bottomNav;

    private SharedPreferences prefs;
    private boolean useVpn = false;
    private String currentTab = "live";

    private final ActivityResultLauncher<ScanOptions> qrLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                if (result.getContents() != null) {
                    applyScannedQr(result.getContents().trim());
                }
            });

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        useVpn = prefs.getBoolean("use_vpn", false);

        webView = findViewById(R.id.webView);
        panelSettings = findViewById(R.id.panelSettings);
        tvModeStatus = findViewById(R.id.tvModeStatus);
        Button btnScanQrTop = findViewById(R.id.btnScanQrTop);
        Button btnScanQrBig = findViewById(R.id.btnScanQrBig);
        btnToggleMode = findViewById(R.id.btnToggleMode);
        Button btnReload = findViewById(R.id.btnReload);
        etLanIp = findViewById(R.id.etLanIp);
        etVpnIp = findViewById(R.id.etVpnIp);
        etPort = findViewById(R.id.etPort);
        Button btnSaveConnect = findViewById(R.id.btnSaveConnect);
        Button btnOpenTailscale = findViewById(R.id.btnOpenTailscale);
        bottomNav = findViewById(R.id.bottomNav);

        etLanIp.setText(prefs.getString("lan_ip", "192.168.0.8"));
        etVpnIp.setText(prefs.getString("vpn_ip", ""));
        etPort.setText(prefs.getString("port", "8088"));

        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        ws.setBuiltInZoomControls(true);
        ws.setDisplayZoomControls(false);

        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                if (url != null && url.startsWith("http") && "recs".equals(currentTab)) {
                    view.evaluateJavascript("if(typeof showTab==='function'){showTab('Recs');}", null);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    showOfflineHelper(getBaseUrl());
                }
            }
        });

        View.OnClickListener openScanner = v -> startQrScan();
        btnScanQrTop.setOnClickListener(openScanner);
        btnScanQrBig.setOnClickListener(openScanner);

        btnToggleMode.setOnClickListener(v -> {
            String vpnIp = prefs.getString("vpn_ip", "").trim();
            if (!useVpn && vpnIp.isEmpty()) {
                Toast.makeText(this, "กรุณาสแกน QR หรือใส่ IP นอกบ้าน (Tailscale) ก่อนค่ะ", Toast.LENGTH_LONG).show();
                bottomNav.setSelectedItemId(R.id.nav_settings);
                return;
            }
            useVpn = !useVpn;
            prefs.edit().putBoolean("use_vpn", useVpn).apply();
            updateHeader();
            if (!"manual".equals(currentTab) && !"settings".equals(currentTab)) {
                loadServer();
            }
        });

        btnReload.setOnClickListener(v -> {
            if ("manual".equals(currentTab)) {
                webView.loadUrl("file:///android_asset/manual.html");
            } else if (!"settings".equals(currentTab)) {
                loadServer();
            }
        });

        btnSaveConnect.setOnClickListener(v -> {
            String lan = etLanIp.getText().toString().trim();
            String vpn = etVpnIp.getText().toString().trim();
            String port = etPort.getText().toString().trim();
            if (lan.isEmpty()) lan = "192.168.0.8";
            if (port.isEmpty()) port = "8088";
            prefs.edit()
                    .putString("lan_ip", lan)
                    .putString("vpn_ip", vpn)
                    .putString("port", port)
                    .apply();
            Toast.makeText(this, "บันทึกการเชื่อมต่อแล้ว กำลังเปิดดูกล้อง...", Toast.LENGTH_SHORT).show();
            bottomNav.setSelectedItemId(R.id.nav_live);
        });

        btnOpenTailscale.setOnClickListener(v -> {
            Intent launch = getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
            if (launch != null) {
                startActivity(launch);
            } else {
                startActivity(new Intent(Intent.ACTION_VIEW,
                        Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn")));
            }
        });

        bottomNav.setOnItemSelectedListener(item -> {
            int id = item.getItemId();
            if (id == R.id.nav_live) {
                currentTab = "live";
                panelSettings.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
                loadServer();
                return true;
            } else if (id == R.id.nav_recs) {
                currentTab = "recs";
                panelSettings.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
                loadServer();
                return true;
            } else if (id == R.id.nav_manual) {
                currentTab = "manual";
                panelSettings.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
                webView.loadUrl("file:///android_asset/manual.html");
                return true;
            } else if (id == R.id.nav_settings) {
                currentTab = "settings";
                webView.setVisibility(View.GONE);
                panelSettings.setVisibility(View.VISIBLE);
                return true;
            }
            return false;
        });

        updateHeader();
        loadServer();
    }

    private void startQrScan() {
        ScanOptions opts = new ScanOptions();
        opts.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        opts.setPrompt("ส่อง QR Code ที่หน้าต่าง 'เปิดดูบนมือถือ' บนคอมพิวเตอร์");
        opts.setBeepEnabled(true);
        opts.setOrientationLocked(false);
        qrLauncher.launch(opts);
    }

    private void applyScannedQr(String raw) {
        try {
            Uri uri = Uri.parse(raw);
            String lan = uri.getQueryParameter("lan");
            String vpn = uri.getQueryParameter("vpn");
            String port = uri.getQueryParameter("port");

            if (lan == null || lan.isEmpty()) {
                lan = uri.getHost();
            }
            if (port == null || port.isEmpty()) {
                int p = uri.getPort();
                port = (p > 0) ? String.valueOf(p) : "8088";
            }
            if (lan == null || lan.isEmpty()) {
                Toast.makeText(this, "QR Code นี้ไม่ใช่ลิงก์ของ CCTV Monitor ค่ะ", Toast.LENGTH_LONG).show();
                return;
            }
            SharedPreferences.Editor ed = prefs.edit()
                    .putString("lan_ip", lan)
                    .putString("port", port)
                    .putBoolean("use_vpn", false);
            if (vpn != null && !vpn.isEmpty()) {
                ed.putString("vpn_ip", vpn);
            }
            ed.apply();

            useVpn = false;
            etLanIp.setText(lan);
            if (vpn != null && !vpn.isEmpty()) etVpnIp.setText(vpn);
            etPort.setText(port);

            Toast.makeText(this, "เชื่อมต่อสำเร็จ! (" + lan + ":" + port + ")", Toast.LENGTH_LONG).show();
            currentTab = "live";
            panelSettings.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            bottomNav.setSelectedItemId(R.id.nav_live);
            loadServer();
        } catch (Exception ex) {
            Toast.makeText(this, "อ่าน QR Code ไม่สำเร็จ: " + ex.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private String getBaseUrl() {
        String ip = useVpn
                ? prefs.getString("vpn_ip", "").trim()
                : prefs.getString("lan_ip", "192.168.0.8").trim();
        if (ip.isEmpty()) ip = prefs.getString("lan_ip", "192.168.0.8").trim();
        String port = prefs.getString("port", "8088").trim();
        if (port.isEmpty()) port = "8088";
        return "http://" + ip + ":" + port + "/";
    }

    private void updateHeader() {
        String url = getBaseUrl().replace("http://", "").replace("/", "");
        if (useVpn) {
            tvModeStatus.setText("โหมดนอกบ้าน VPN • " + url);
            btnToggleMode.setText("สลับในบ้าน");
        } else {
            tvModeStatus.setText("โหมดในบ้าน Wi-Fi • " + url);
            btnToggleMode.setText("สลับ VPN");
        }
    }

    private void loadServer() {
        updateHeader();
        webView.loadUrl(getBaseUrl() + "?app=1");
    }

    private void showOfflineHelper(String triedUrl) {
        String html = "<!DOCTYPE html><html lang='th'><head><meta charset='utf-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                + "<style>body{font-family:sans-serif;background:#F3F5F9;color:#0F172A;padding:22px;text-align:center}"
                + ".box{background:#fff;border-radius:16px;padding:22px;box-shadow:0 2px 8px rgba(0,0,0,.08)}"
                + "h2{color:#DC2626;margin-top:0}p{color:#475569;line-height:1.65;font-size:15px}"
                + "code{background:#E2E8F0;padding:3px 8px;border-radius:6px;color:#0F172A}</style></head><body>"
                + "<div class='box'><h2>ยังไม่เชื่อมต่อกับคอมที่บ้าน</h2>"
                + "<p>ที่อยู่ที่ลองเชื่อม: <code>" + triedUrl + "</code></p>"
                + "<p><b>วิธีเชื่อมง่ายสุด (2 วินาที):</b><br>"
                + "1. เปิดโปรแกรม <b>CCTV Router Monitor</b> บนคอม<br>"
                + "2. กดปุ่ม <b>เปิดดูบนมือถือ</b> แล้วกด <b>เปิดพอร์ต Firewall (8088)</b> 1 ครั้ง<br>"
                + "3. แตะปุ่มสีเขียว <b>สแกน QR</b> ด้านขวาบนของแอปนี้ แล้วส่องที่ QR บนจอคอมได้เลยค่ะ</p>"
                + "</div></body></html>";
        webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (webView != null) {
            webView.onPause();
            if ("live".equals(currentTab)) {
                webView.evaluateJavascript("if(typeof closeViewer==='function'){closeViewer();}", null);
            }
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
        }
    }

    @Override
    public void onBackPressed() {
        if (webView.getVisibility() == View.VISIBLE && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
