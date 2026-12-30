package com.cctv.monitor;

import android.annotation.SuppressLint;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

import com.google.android.material.bottomnavigation.BottomNavigationView;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.textfield.TextInputLayout;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

public class MainActivity extends AppCompatActivity {

    private static final String PREFS = "cctv_mobile_prefs";
    private static final int PROBE_TIMEOUT_MS = 2600;

    private WebView webView;
    private ScrollView panelSettings;
    private ScrollView panelOffline;
    private ProgressBar progressBar;
    private View viewStatusDot;
    private TextView tvModeStatus;
    private TextView tvOfflineUrl;
    private TextView tvTestResult;
    private Button btnToggleMode;
    private EditText etLanIp, etVpnIp, etPort;
    private TextInputLayout tilLanIp, tilVpnIp, tilPort;
    private MaterialSwitch swAutoFailover;
    private BottomNavigationView bottomNav;

    private SharedPreferences prefs;
    private boolean useVpn = false;
    private boolean autoFailover = true;
    private String currentTab = "live";
    private String loadedServerUrl = "";
    private boolean serverReachable = false;
    private boolean viewerOpen = false;
    private long lastLatencyMs = -1;

    private final ExecutorService ioPool = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicInteger connectSeq = new AtomicInteger(0);

    private final ActivityResultLauncher<ScanOptions> qrLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                if (result.getContents() != null) {
                    applyScannedQr(result.getContents().trim());
                }
            });

    private final class AndroidBridge {
        @JavascriptInterface
        public void setKeepScreenOn(boolean enable) {
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                if (enable) {
                    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                } else {
                    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                }
            });
        }

        @JavascriptInterface
        public void setViewerOpen(boolean open) {
            viewerOpen = open;
        }

        @JavascriptInterface
        public void openExternalUrl(String url) {
            if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) return;
            mainHandler.post(() -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) {
                }
            });
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        useVpn = prefs.getBoolean("use_vpn", false);
        autoFailover = prefs.getBoolean("auto_failover", true);

        View headerBar = findViewById(R.id.headerBar);
        webView = findViewById(R.id.webView);
        panelSettings = findViewById(R.id.panelSettings);
        panelOffline = findViewById(R.id.panelOffline);
        progressBar = findViewById(R.id.progressBar);
        viewStatusDot = findViewById(R.id.viewStatusDot);
        tvModeStatus = findViewById(R.id.tvModeStatus);
        tvOfflineUrl = findViewById(R.id.tvOfflineUrl);
        tvTestResult = findViewById(R.id.tvTestResult);
        Button btnScanQrTop = findViewById(R.id.btnScanQrTop);
        Button btnScanQrBig = findViewById(R.id.btnScanQrBig);
        btnToggleMode = findViewById(R.id.btnToggleMode);
        Button btnReload = findViewById(R.id.btnReload);
        Button btnRetryOffline = findViewById(R.id.btnRetryOffline);
        Button btnSwitchOffline = findViewById(R.id.btnSwitchOffline);
        Button btnScanOffline = findViewById(R.id.btnScanOffline);
        etLanIp = findViewById(R.id.etLanIp);
        etVpnIp = findViewById(R.id.etVpnIp);
        etPort = findViewById(R.id.etPort);
        tilLanIp = findViewById(R.id.tilLanIp);
        tilVpnIp = findViewById(R.id.tilVpnIp);
        tilPort = findViewById(R.id.tilPort);
        swAutoFailover = findViewById(R.id.swAutoFailover);
        Button btnTestConnect = findViewById(R.id.btnTestConnect);
        Button btnSaveConnect = findViewById(R.id.btnSaveConnect);
        Button btnOpenTailscale = findViewById(R.id.btnOpenTailscale);
        Button btnCopyIosLink = findViewById(R.id.btnCopyIosLink);
        bottomNav = findViewById(R.id.bottomNav);

        // Android 15 edge-to-edge safe-area insets
        final int hdrPadTop = headerBar.getPaddingTop();
        final int hdrPadLeft = headerBar.getPaddingLeft();
        final int hdrPadRight = headerBar.getPaddingRight();
        final int hdrPadBottom = headerBar.getPaddingBottom();
        final int navPadBottom = bottomNav.getPaddingBottom();
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.rootLayout), (v, insets) -> {
            Insets sys = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            headerBar.setPadding(hdrPadLeft, hdrPadTop + sys.top, hdrPadRight, hdrPadBottom);
            bottomNav.setPadding(0, 0, 0, navPadBottom + sys.bottom);
            return insets;
        });

        etLanIp.setText(prefs.getString("lan_ip", "192.168.0.8"));
        etVpnIp.setText(prefs.getString("vpn_ip", ""));
        etPort.setText(prefs.getString("port", "8088"));
        swAutoFailover.setChecked(autoFailover);
        swAutoFailover.setOnCheckedChangeListener((btn, checked) -> {
            autoFailover = checked;
            prefs.edit().putBoolean("auto_failover", checked).apply();
        });

        configureWebView();

        View.OnClickListener openScanner = v -> startQrScan();
        btnScanQrTop.setOnClickListener(openScanner);
        btnScanQrBig.setOnClickListener(openScanner);
        btnScanOffline.setOnClickListener(openScanner);

        View.OnClickListener toggleModeAction = v -> toggleNetworkMode();
        btnToggleMode.setOnClickListener(toggleModeAction);
        btnSwitchOffline.setOnClickListener(toggleModeAction);

        btnRetryOffline.setOnClickListener(v -> connectAndLoad(true));

        btnReload.setOnClickListener(v -> {
            if ("manual".equals(currentTab)) {
                webView.loadUrl("file:///android_asset/manual.html");
            } else if ("settings".equals(currentTab)) {
                runConnectionTest();
            } else {
                connectAndLoad(true);
            }
        });

        btnTestConnect.setOnClickListener(v -> runConnectionTest());

        btnSaveConnect.setOnClickListener(v -> {
            if (!validateAndSaveInputs()) return;
            Toast.makeText(this, "บันทึกการเชื่อมต่อแล้ว กำลังเปิดดูกล้อง...", Toast.LENGTH_SHORT).show();
            loadedServerUrl = "";
            serverReachable = false;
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

        btnCopyIosLink.setOnClickListener(v -> {
            String link = getActiveBaseUrl();
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null) {
                cm.setPrimaryClip(ClipData.newPlainText("CCTV iOS Web App", link));
                Toast.makeText(this, "คัดลอกลิงก์แล้ว: " + link, Toast.LENGTH_LONG).show();
            }
        });

        bottomNav.setOnItemSelectedListener(item -> {
            int id = item.getItemId();
            if (id == R.id.nav_live) {
                switchToServerTab("live");
                return true;
            } else if (id == R.id.nav_recs) {
                switchToServerTab("recs");
                return true;
            } else if (id == R.id.nav_manual) {
                currentTab = "manual";
                panelSettings.setVisibility(View.GONE);
                panelOffline.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
                webView.loadUrl("file:///android_asset/manual.html");
                return true;
            } else if (id == R.id.nav_settings) {
                currentTab = "settings";
                webView.setVisibility(View.GONE);
                panelOffline.setVisibility(View.GONE);
                panelSettings.setVisibility(View.VISIBLE);
                return true;
            }
            return false;
        });

        // Predictable back gesture: close fullscreen viewer -> return to live tab -> exit
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (viewerOpen && webView.getVisibility() == View.VISIBLE) {
                    viewerOpen = false;
                    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    webView.evaluateJavascript("if(typeof closeViewer==='function'){closeViewer();}", null);
                    return;
                }
                if (!"live".equals(currentTab)) {
                    bottomNav.setSelectedItemId(R.id.nav_live);
                    return;
                }
                if (webView.getVisibility() == View.VISIBLE && webView.canGoBack()) {
                    webView.goBack();
                    return;
                }
                setEnabled(false);
                getOnBackPressedDispatcher().onBackPressed();
            }
        });

        updateHeader(ConnectionState.CONNECTING);
        connectAndLoad(true);
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void configureWebView() {
        webView.setBackgroundColor(Color.parseColor("#0B1120"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        ws.setBuiltInZoomControls(true);
        ws.setDisplayZoomControls(false);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);

        webView.addJavascriptInterface(new AndroidBridge(), "AndroidBridge");
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                super.onPageStarted(view, url, favicon);
                progressBar.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                progressBar.setVisibility(View.GONE);
                if (url != null && url.startsWith("http")) {
                    serverReachable = true;
                    panelOffline.setVisibility(View.GONE);
                    if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
                        webView.setVisibility(View.VISIBLE);
                    }
                    syncWebTab();
                    updateHeader(ConnectionState.ONLINE);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    progressBar.setVisibility(View.GONE);
                    String url = request.getUrl() != null ? request.getUrl().toString() : getActiveBaseUrl();
                    if (url.startsWith("http")) {
                        serverReachable = false;
                        loadedServerUrl = "";
                        showOfflinePanel(getActiveBaseUrl());
                    }
                }
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                loadedServerUrl = "";
                serverReachable = false;
                Toast.makeText(MainActivity.this, "กำลังกู้คืนหน้าแสดงผลกล้องอัตโนมัติ...", Toast.LENGTH_SHORT).show();
                mainHandler.postDelayed(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        recreate();
                    }
                }, 400);
                return true;
            }
        });
    }

    private void switchToServerTab(String targetTab) {
        currentTab = targetTab;
        panelSettings.setVisibility(View.GONE);
        String activeBase = getActiveBaseUrl();
        if (serverReachable && activeBase.equals(loadedServerUrl)
                && webView.getUrl() != null && webView.getUrl().startsWith(activeBase)) {
            // Instant 0ms tab switch without reloading the WebView!
            panelOffline.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            syncWebTab();
            return;
        }
        connectAndLoad(false);
    }

    private void syncWebTab() {
        if ("recs".equals(currentTab)) {
            webView.evaluateJavascript("if(typeof showTab==='function'){showTab('Recs');}", null);
        } else if ("live".equals(currentTab)) {
            webView.evaluateJavascript("if(typeof showTab==='function'){showTab('Cams');}", null);
        }
    }

    private void toggleNetworkMode() {
        String vpnIp = prefs.getString("vpn_ip", "").trim();
        if (!useVpn && vpnIp.isEmpty()) {
            Toast.makeText(this, "กรุณาสแกน QR หรือใส่ IP นอกบ้าน (Tailscale) ก่อนครับ", Toast.LENGTH_LONG).show();
            bottomNav.setSelectedItemId(R.id.nav_settings);
            return;
        }
        useVpn = !useVpn;
        prefs.edit().putBoolean("use_vpn", useVpn).apply();
        loadedServerUrl = "";
        serverReachable = false;
        updateHeader(ConnectionState.CONNECTING);
        if (!"manual".equals(currentTab) && !"settings".equals(currentTab)) {
            connectAndLoad(true);
        }
    }

    private boolean validateAndSaveInputs() {
        tilLanIp.setError(null);
        tilVpnIp.setError(null);
        tilPort.setError(null);

        String lan = etLanIp.getText().toString().trim();
        String vpn = etVpnIp.getText().toString().trim();
        String portStr = etPort.getText().toString().trim();
        boolean valid = true;

        if (lan.isEmpty()) {
            tilLanIp.setError("กรุณาใส่ IP เครื่องคอมในบ้าน เช่น 192.168.0.8");
            valid = false;
        } else if (!isValidHost(lan)) {
            tilLanIp.setError("รูปแบบ IP ไม่ถูกต้อง (ตัวอย่าง: 192.168.0.8)");
            valid = false;
        }

        if (!vpn.isEmpty() && !isValidHost(vpn)) {
            tilVpnIp.setError("รูปแบบ IP Tailscale ไม่ถูกต้อง (ตัวอย่าง: 100.x.x.x)");
            valid = false;
        }

        if (portStr.isEmpty()) portStr = "8088";
        try {
            int p = Integer.parseInt(portStr);
            if (p < 1 || p > 65535) {
                tilPort.setError("พอร์ตต้องอยู่ระหว่าง 1 - 65535");
                valid = false;
            }
        } catch (NumberFormatException ex) {
            tilPort.setError("กรุณาใส่ตัวเลขพอร์ต เช่น 8088");
            valid = false;
        }

        if (!valid) return false;

        prefs.edit()
                .putString("lan_ip", lan)
                .putString("vpn_ip", vpn)
                .putString("port", portStr)
                .putBoolean("auto_failover", swAutoFailover.isChecked())
                .apply();
        return true;
    }

    private boolean isValidHost(String host) {
        return host.matches("^[A-Za-z0-9.-]{3,120}$") && !host.contains(" ");
    }

    private static final class ProbeResult {
        final boolean ok;
        final long latencyMs;
        final String summary;

        ProbeResult(boolean ok, long latencyMs, String summary) {
            this.ok = ok;
            this.latencyMs = latencyMs;
            this.summary = summary;
        }
    }

    private ProbeResult probeEndpoint(String baseUrl) {
        long t0 = System.currentTimeMillis();
        // Try fast /api/health first; fall back to /api/status for older server versions
        for (String path : new String[]{"api/health", "api/status"}) {
            HttpURLConnection conn = null;
            try {
                URL url = new URL(baseUrl + path);
                conn = (HttpURLConnection) url.openConnection();
                conn.setConnectTimeout(PROBE_TIMEOUT_MS);
                conn.setReadTimeout(PROBE_TIMEOUT_MS);
                conn.setRequestMethod("GET");
                int code = conn.getResponseCode();
                long elapsed = Math.max(1, System.currentTimeMillis() - t0);
                if (code == 200) {
                    StringBuilder sb = new StringBuilder();
                    try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
                        String line;
                        while ((line = br.readLine()) != null) sb.append(line);
                    }
                    String summary = "";
                    try {
                        JSONObject obj = new JSONObject(sb.toString());
                        if (obj.has("version")) {
                            summary = "เซิร์ฟเวอร์ v" + obj.optString("version");
                        } else if (obj.has("online_count")) {
                            summary = "กล้องออนไลน์ " + obj.optInt("online_count") + " ตัว";
                        }
                    } catch (Exception ignored) {
                    }
                    return new ProbeResult(true, elapsed, summary);
                }
            } catch (Exception ignored) {
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        return new ProbeResult(false, -1, "");
    }

    private void connectAndLoad(boolean forceReload) {
        final int seq = connectSeq.incrementAndGet();
        final String primaryUrl = getActiveBaseUrl();
        final String fallbackUrl = getAlternateBaseUrl();
        final boolean canFailover = autoFailover && !fallbackUrl.isEmpty() && !fallbackUrl.equals(primaryUrl);

        progressBar.setVisibility(View.VISIBLE);
        updateHeader(ConnectionState.CONNECTING);

        ioPool.execute(() -> {
            ProbeResult primary = probeEndpoint(primaryUrl);
            if (seq != connectSeq.get()) return;

            if (primary.ok) {
                lastLatencyMs = primary.latencyMs;
                mainHandler.post(() -> {
                    if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                    loadReadyServer(primaryUrl, forceReload);
                });
                return;
            }

            // Smart automatic failover between Home Wi-Fi and Tailscale VPN!
            if (canFailover) {
                ProbeResult alt = probeEndpoint(fallbackUrl);
                if (seq != connectSeq.get()) return;
                if (alt.ok) {
                    useVpn = !useVpn;
                    prefs.edit().putBoolean("use_vpn", useVpn).apply();
                    lastLatencyMs = alt.latencyMs;
                    mainHandler.post(() -> {
                        if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                        Toast.makeText(this,
                                useVpn ? "สลับเป็นโหมดนอกบ้าน (VPN) ให้อัตโนมัติแล้ว"
                                       : "กลับมาใช้โหมดในบ้าน (Wi-Fi) อัตโนมัติแล้ว",
                                Toast.LENGTH_SHORT).show();
                        loadReadyServer(fallbackUrl, true);
                    });
                    return;
                }
            }

            lastLatencyMs = -1;
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                progressBar.setVisibility(View.GONE);
                serverReachable = false;
                loadedServerUrl = "";
                showOfflinePanel(primaryUrl);
            });
        });
    }

    private void loadReadyServer(String baseUrl, boolean forceReload) {
        serverReachable = true;
        panelOffline.setVisibility(View.GONE);
        if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
            webView.setVisibility(View.VISIBLE);
        }
        updateHeader(ConnectionState.ONLINE);
        if (forceReload || !baseUrl.equals(loadedServerUrl)
                || webView.getUrl() == null || !webView.getUrl().startsWith(baseUrl)) {
            loadedServerUrl = baseUrl;
            webView.loadUrl(baseUrl + "?app=1");
        } else {
            progressBar.setVisibility(View.GONE);
            syncWebTab();
            webView.evaluateJavascript("if(typeof loadStatus==='function'){loadStatus(true);}", null);
        }
    }

    private void runConnectionTest() {
        if (!validateAndSaveInputs()) return;
        final String targetUrl = getActiveBaseUrl();
        tvTestResult.setVisibility(View.VISIBLE);
        tvTestResult.setTextColor(Color.parseColor("#38BDF8"));
        tvTestResult.setText("กำลังทดสอบการเชื่อมต่อ " + targetUrl + " ...");
        progressBar.setVisibility(View.VISIBLE);

        ioPool.execute(() -> {
            ProbeResult res = probeEndpoint(targetUrl);
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                progressBar.setVisibility(View.GONE);
                if (res.ok) {
                    lastLatencyMs = res.latencyMs;
                    updateHeader(ConnectionState.ONLINE);
                    tvTestResult.setTextColor(Color.parseColor("#4ADE80"));
                    String extra = res.summary.isEmpty() ? "" : " • " + res.summary;
                    tvTestResult.setText("เชื่อมต่อสำเร็จ (" + res.latencyMs + " ms" + extra + ")");
                } else {
                    updateHeader(ConnectionState.OFFLINE);
                    tvTestResult.setTextColor(Color.parseColor("#F87171"));
                    tvTestResult.setText("เชื่อมต่อไม่ได้ที่ " + targetUrl
                            + " — เช็กว่าคอมเปิดโปรแกรมอยู่และเปิดพอร์ต Firewall 8088 แล้ว");
                }
            });
        });
    }

    private void showOfflinePanel(String triedUrl) {
        updateHeader(ConnectionState.OFFLINE);
        tvOfflineUrl.setText(triedUrl);
        if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
            webView.setVisibility(View.GONE);
            panelOffline.setVisibility(View.VISIBLE);
        }
    }

    private void startQrScan() {
        ScanOptions opts = new ScanOptions();
        opts.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        opts.setPrompt("ส่อง QR Code ด้านขวาในหน้าต่าง 'เปิดดูบนมือถือ' บนคอม");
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
                Toast.makeText(this, "QR Code นี้ไม่ใช่ลิงก์ของ CCTV Monitor ครับ", Toast.LENGTH_LONG).show();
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

            loadedServerUrl = "";
            serverReachable = false;
            Toast.makeText(this, "ซิงก์สำเร็จ! (" + lan + ":" + port + ")", Toast.LENGTH_SHORT).show();
            currentTab = "live";
            panelSettings.setVisibility(View.GONE);
            panelOffline.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            bottomNav.setSelectedItemId(R.id.nav_live);
            connectAndLoad(true);
        } catch (Exception ex) {
            Toast.makeText(this, "อ่าน QR Code ไม่สำเร็จ: " + ex.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private String getActiveBaseUrl() {
        String ip = useVpn
                ? prefs.getString("vpn_ip", "").trim()
                : prefs.getString("lan_ip", "192.168.0.8").trim();
        if (ip.isEmpty()) ip = prefs.getString("lan_ip", "192.168.0.8").trim();
        String port = prefs.getString("port", "8088").trim();
        if (port.isEmpty()) port = "8088";
        return "http://" + ip + ":" + port + "/";
    }

    private String getAlternateBaseUrl() {
        String ip = useVpn
                ? prefs.getString("lan_ip", "").trim()
                : prefs.getString("vpn_ip", "").trim();
        if (ip.isEmpty()) return "";
        String port = prefs.getString("port", "8088").trim();
        if (port.isEmpty()) port = "8088";
        return "http://" + ip + ":" + port + "/";
    }

    private enum ConnectionState { CONNECTING, ONLINE, OFFLINE }

    private void updateHeader(ConnectionState state) {
        String host = getActiveBaseUrl().replace("http://", "").replace("/", "");
        String modeLabel = useVpn ? "VPN" : "Wi-Fi";
        String pingTxt = (state == ConnectionState.ONLINE && lastLatencyMs > 0) ? (" • " + lastLatencyMs + " ms") : "";

        if (state == ConnectionState.ONLINE) {
            tvModeStatus.setText(modeLabel + " • " + host + pingTxt);
            tvModeStatus.setTextColor(Color.parseColor("#86EFAC"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor("#22C55E")));
        } else if (state == ConnectionState.CONNECTING) {
            tvModeStatus.setText("กำลังเชื่อมต่อ " + modeLabel + " • " + host);
            tvModeStatus.setTextColor(Color.parseColor("#FDE047"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor("#FACC15")));
        } else {
            tvModeStatus.setText("ออฟไลน์ • " + host);
            tvModeStatus.setTextColor(Color.parseColor("#FCA5A5"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor("#EF4444")));
        }

        btnToggleMode.setText(useVpn ? "Wi-Fi" : "VPN");
    }

    @Override
    protected void onPause() {
        super.onPause();
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (webView != null) {
            if (viewerOpen) {
                viewerOpen = false;
                webView.evaluateJavascript("if(typeof closeViewer==='function'){closeViewer();}", null);
            }
            webView.onPause();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
            if (serverReachable && ("live".equals(currentTab) || "recs".equals(currentTab))) {
                webView.evaluateJavascript("if(typeof loadStatus==='function'){loadStatus(false);}", null);
            }
        }
    }

    @Override
    protected void onDestroy() {
        connectSeq.incrementAndGet();
        ioPool.shutdownNow();
        if (webView != null) {
            webView.loadUrl("about:blank");
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
