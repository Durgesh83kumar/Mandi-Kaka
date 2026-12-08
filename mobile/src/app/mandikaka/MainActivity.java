package app.mandikaka;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Outline;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewOutlineProvider;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;

/** Shows the Mandi Kaka website full screen, with the microphone and location. */
public class MainActivity extends Activity {
    private static final String HOST = "mandi-kaka.vercel.app";
    private static final String HOME = "https://" + HOST + "/";
    private static final int MICROPHONE = 1;
    private static final int LOCATION = 2;

    private WebView web;
    private ImageView loading;
    private PermissionRequest microphoneRequest;
    private GeolocationPermissions.Callback locationCallback;
    private String locationOrigin;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(Color.rgb(6, 20, 32));
        getWindow().setNavigationBarColor(Color.rgb(6, 20, 32));

        web = new WebView(this);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(6, 20, 32));
        web.setBackgroundColor(Color.TRANSPARENT);  // No white flash while loading.
        frame.addView(web);
        loading = loadingPicture();
        int size = Math.round(150 * getResources().getDisplayMetrics().density);
        frame.addView(loading, new FrameLayout.LayoutParams(size, size, Gravity.CENTER));
        // Newer Android draws under the system bars, so keep the page clear of them.
        frame.setOnApplyWindowInsetsListener((View view, android.view.WindowInsets insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        setContentView(frame);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);  // Past conversations are kept here.
        settings.setGeolocationEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);  // So that Kaka's voice can play.

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (ours(url)) return false;
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, url));
                } catch (ActivityNotFoundException ignored) {
                    // No app can open this link.
                }
                return true;
            }

            // The page has something to show; its own opening screen takes over.
            @Override
            public void onPageCommitVisible(WebView view, String url) {
                hideLoading();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) view.loadUrl("file:///android_asset/offline.html");
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                boolean audio = false;
                for (String resource : request.getResources()) {
                    audio |= PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resource);
                }
                if (!audio || !ours(request.getOrigin())) {
                    request.deny();
                } else if (granted(Manifest.permission.RECORD_AUDIO)) {
                    allowMicrophone(request);
                } else {
                    microphoneRequest = request;
                    requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, MICROPHONE);
                }
            }

            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                if (!ours(Uri.parse(origin))) {
                    callback.invoke(origin, false, false);
                } else if (granted(Manifest.permission.ACCESS_COARSE_LOCATION)) {
                    callback.invoke(origin, true, false);
                } else {
                    locationOrigin = origin;
                    locationCallback = callback;
                    requestPermissions(new String[] {Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION}, LOCATION);
                }
            }
        });

        web.loadUrl(HOME);
    }

    /** Kaka's face, gently pulsing until the website arrives. */
    private ImageView loadingPicture() {
        ImageView picture = new ImageView(this);
        // The adaptive launcher artwork has padding that would show inside this circle.
        picture.setImageResource(R.drawable.startup_portrait);
        picture.setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setOval(0, 0, view.getWidth(), view.getHeight());
            }
        });
        picture.setClipToOutline(true);
        picture.setScaleX(0.6f);
        picture.setScaleY(0.6f);
        picture.setAlpha(0f);
        picture.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(450).withEndAction(() -> pulse(picture, 1.08f));
        return picture;
    }

    private void pulse(ImageView picture, float scale) {
        if (loading != picture) return;
        picture.animate().scaleX(scale).scaleY(scale).setDuration(600)
                .withEndAction(() -> pulse(picture, scale > 1f ? 1f : 1.08f));
    }

    private void hideLoading() {
        if (loading == null) return;
        ImageView picture = loading;
        loading = null;
        picture.animate().cancel();
        picture.animate().alpha(0f).setDuration(250).withEndAction(() -> picture.setVisibility(View.GONE));
    }

    /** Only our own secure website may use the microphone and location. */
    private static boolean ours(Uri url) {
        return "https".equals(url.getScheme()) && HOST.equals(url.getHost());
    }

    private boolean granted(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    private static void allowMicrophone(PermissionRequest request) {
        request.grant(new String[] {PermissionRequest.RESOURCE_AUDIO_CAPTURE});
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        if (code == MICROPHONE && microphoneRequest != null) {
            if (granted(Manifest.permission.RECORD_AUDIO)) allowMicrophone(microphoneRequest);
            else microphoneRequest.deny();
            microphoneRequest = null;
        } else if (code == LOCATION && locationCallback != null) {
            locationCallback.invoke(locationOrigin, granted(Manifest.permission.ACCESS_COARSE_LOCATION), false);
            locationCallback = null;
        }
    }

    // Stop the call when the farmer leaves the app, so the microphone does not stay on.
    @Override
    protected void onStop() {
        super.onStop();
        web.evaluateJavascript("window.dispatchEvent(new Event('pagehide'))", null);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }
}
