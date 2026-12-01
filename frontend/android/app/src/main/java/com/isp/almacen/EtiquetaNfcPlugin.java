package com.isp.almacen;

import android.content.Intent;
import android.nfc.NdefMessage;
import android.nfc.NdefRecord;
import android.nfc.NfcAdapter;
import android.os.Build;
import android.os.Parcelable;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * Al acercar el celular a la etiqueta NFC de una herramienta, Android abre
 * esta app (ver el intent-filter NDEF_DISCOVERED text/plain del
 * AndroidManifest) y aquí se saca el texto grabado para mandarlo al JS, que
 * lo muestra en una tarjeta (ver LectorEtiquetaNfc.jsx). No usa red: los
 * datos vienen en la etiqueta.
 */
@CapacitorPlugin(name = "EtiquetaNfc")
public class EtiquetaNfcPlugin extends Plugin {

    @Override
    public void load() {
        // App cerrada: la etiqueta llega en el intent con el que se abrió.
        revisar(getActivity().getIntent());
    }

    @Override
    protected void handleOnNewIntent(Intent intent) {
        // App ya abierta (launchMode singleTask): llega como intent nuevo.
        super.handleOnNewIntent(intent);
        revisar(intent);
    }

    private void revisar(Intent intent) {
        if (intent == null || !NfcAdapter.ACTION_NDEF_DISCOVERED.equals(intent.getAction())) return;
        String texto = leerTexto(intent);
        // Que no se vuelva a mostrar si Android recrea la pantalla (al girar).
        intent.setAction(Intent.ACTION_MAIN);
        if (texto == null || texto.isEmpty()) return;
        JSObject datos = new JSObject();
        datos.put("texto", texto);
        // retainUntilConsumed: si el JS todavía no carga (app recién abierta),
        // se entrega en cuanto se registre el listener.
        notifyListeners("etiqueta", datos, true);
    }

    @SuppressWarnings("deprecation")
    private static Parcelable[] mensajes(Intent intent) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            return intent.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES, NdefMessage.class);
        }
        return intent.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES);
    }

    private static String leerTexto(Intent intent) {
        Parcelable[] crudos = mensajes(intent);
        if (crudos == null) return null;
        StringBuilder sb = new StringBuilder();
        for (Parcelable crudo : crudos) {
            for (NdefRecord registro : ((NdefMessage) crudo).getRecords()) {
                String texto = textoDe(registro);
                if (texto == null) continue;
                if (sb.length() > 0) sb.append('\n');
                sb.append(texto);
            }
        }
        return sb.toString();
    }

    /** Registro "Texto" de NFC Tools (RTD_TEXT) o un MIME text/plain. */
    private static String textoDe(NdefRecord registro) {
        byte[] payload = registro.getPayload();
        if (payload == null || payload.length == 0) return null;
        if (registro.getTnf() == NdefRecord.TNF_WELL_KNOWN && Arrays.equals(registro.getType(), NdefRecord.RTD_TEXT)) {
            // Byte 0: bit 7 = UTF-16, bits 0-5 = largo del código de idioma ("es", "en").
            int estado = payload[0];
            int largoIdioma = estado & 0x3F;
            int inicio = 1 + largoIdioma;
            if (inicio > payload.length) return null;
            return new String(payload, inicio, payload.length - inicio,
                    (estado & 0x80) != 0 ? StandardCharsets.UTF_16 : StandardCharsets.UTF_8);
        }
        if (registro.getTnf() == NdefRecord.TNF_MIME_MEDIA
                && "text/plain".equals(new String(registro.getType(), StandardCharsets.US_ASCII))) {
            return new String(payload, StandardCharsets.UTF_8);
        }
        return null;
    }
}
