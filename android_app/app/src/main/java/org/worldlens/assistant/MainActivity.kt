package org.worldlens.assistant

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlin.math.roundToInt

class MainActivity : ComponentActivity() {
    private val model: AssistantModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
                if (allowed) model.startCamera() else model.cameraPermissionDenied()
            }
            val mic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
                if (allowed) model.startRecording() else model.microphonePermissionDenied()
            }
            val scheme = if (isSystemInDarkTheme()) darkColorScheme(primary = Color(0xFF82D6C8))
                else lightColorScheme(primary = Color(0xFF00685D))
            MaterialTheme(colorScheme = scheme) {
                AssistantScreen(
                    model,
                    requestCamera = {
                        if (hasPermission(Manifest.permission.CAMERA)) model.startCamera()
                        else camera.launch(Manifest.permission.CAMERA)
                    },
                    requestMic = {
                        if (hasPermission(Manifest.permission.RECORD_AUDIO)) model.startRecording()
                        else mic.launch(Manifest.permission.RECORD_AUDIO)
                    },
                )
            }
        }
    }

    override fun onStart() {
        super.onStart()
        model.foreground(true)
    }

    override fun onStop() {
        model.foreground(false)
        super.onStop()
    }

    private fun hasPermission(permission: String) =
        ContextCompat.checkSelfPermission(this, permission) == PackageManager.PERMISSION_GRANTED
}

@Composable
private fun AssistantScreen(model: AssistantModel, requestCamera: () -> Unit, requestMic: () -> Unit) {
    var consentDialog by remember { mutableStateOf(false) }
    var deleteDialog by remember { mutableStateOf(false) }
    val capabilities = model.capabilities

    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 20.dp)) {
            Text(
                "WorldLens",
                Modifier.padding(top = 16.dp, bottom = 8.dp).semantics { heading() },
                style = MaterialTheme.typography.headlineMedium,
            )
            if (model.cameraState == CameraState.Live || model.cameraState == CameraState.Starting) {
                Action("Stop camera", model::stopCamera)
            }
            Text(
                model.status,
                Modifier.fillMaxWidth().padding(vertical = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodyLarge,
            )
            HorizontalDivider()
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (capabilities == null) {
                    Heading("Connect to WorldLens")
                    OutlinedTextField(
                        value = model.address,
                        onValueChange = { model.address = it },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("Backend HTTPS address") },
                        placeholder = { Text("https://192.168.1.20:8000") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                        singleLine = true,
                        enabled = !model.working,
                    )
                    OutlinedTextField(
                        value = model.token,
                        onValueChange = { model.token = it },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("App access token") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        enabled = !model.working,
                    )
                    Action("Connect", model::connect, enabled = !model.working)
                } else {
                    Heading("Camera")
                    Text(model.cameraState.label)
                    if (model.canStart) {
                        Action("Start with permission", { consentDialog = true })
                        TextButton(onClick = model::changeConnection) { Text("Change backend connection") }
                    }
                    if (model.hasSession) {
                        OutlinedButton(
                            onClick = { deleteDialog = true },
                            enabled = !model.deleting,
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                        ) { Text("Stop & delete session") }
                    }
                    HorizontalDivider()
                    Heading("Question and answer language")
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        AnswerLanguage.entries.forEach { option ->
                            FilterChip(
                                selected = model.language == option,
                                onClick = { model.language = option },
                                label = { Text(option.label) },
                                modifier = Modifier.heightIn(min = 48.dp),
                                enabled = !model.recording && !model.working && !model.deleting,
                            )
                        }
                    }
                    if (model.hasSession) {
                        Heading("Ask about recent frames")
                        if (capabilities.voiceInput) {
                            if (model.recording) Action("Stop recording and ask", model::finishRecording)
                            else Action("Record question", requestMic, enabled = model.canRecord)
                        }
                        OutlinedTextField(
                            value = model.question,
                            onValueChange = { model.question = it.take(1000) },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("Your question") },
                            placeholder = { Text("What does the sign say?") },
                            minLines = 2,
                            enabled = model.canAsk,
                        )
                        Action("Ask WorldLens", { model.askQuestion() }, model.canAsk && model.question.isNotBlank())
                        model.answer?.let { reply ->
                            Heading("Answer")
                            Text(reply.text, style = MaterialTheme.typography.bodyLarge)
                            reply.capturedAt?.let { Text("Evidence captured at ${displayTime(it)}") }
                            reply.choices.forEach { frame ->
                                OutlinedButton(
                                    onClick = { model.askQuestion(frame) },
                                    enabled = model.canAsk,
                                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                ) {
                                    Text(listOf("Frame at ${displayTime(frame.capturedAt)}", frame.description)
                                        .filter(String::isNotBlank).joinToString(". "))
                                }
                            }
                            Action("Repeat answer", model::repeatAnswer, enabled = model.canAsk)
                        }
                        OutlinedButton(
                            onClick = model::stopSpeaking,
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                        ) { Text("Stop voice") }
                        Text("Speech rate ${(model.speechRate * 100).roundToInt()}%")
                        Slider(
                            value = model.speechRate,
                            onValueChange = { model.speechRate = it },
                            modifier = Modifier.semantics { contentDescription = "Speech rate" },
                            valueRange = 0.75f..1.25f,
                            steps = 3,
                        )
                    }
                }
            }
        }
    }

    if (consentDialog && capabilities != null) {
        AlertDialog(
            onDismissRequest = { consentDialog = false },
            title = { Text("Consent to start the camera") },
            text = {
                Column(
                    Modifier.heightIn(max = 320.dp).verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("This Android build processes questions on your laptop.")
                    Text(capabilities.consentText)
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    consentDialog = false
                    requestCamera()
                }) { Text("Everyone agrees") }
            },
            dismissButton = { TextButton(onClick = { consentDialog = false }) { Text("Cancel") } },
        )
    }
    if (deleteDialog) {
        AlertDialog(
            onDismissRequest = { deleteDialog = false },
            title = { Text("Delete this session?") },
            text = { Text("The camera will stop and the laptop will delete this session’s frames and answers.") },
            confirmButton = {
                TextButton(onClick = {
                    deleteDialog = false
                    model.deleteSession()
                }) { Text("Delete session") }
            },
            dismissButton = { TextButton(onClick = { deleteDialog = false }) { Text("Keep session") } },
        )
    }
}

@Composable
private fun Heading(text: String) {
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
}

@Composable
private fun Action(label: String, onClick: () -> Unit, enabled: Boolean = true) {
    Button(onClick, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = enabled) { Text(label) }
}

private fun displayTime(time: Instant): String = DateTimeFormatter.ofLocalizedTime(FormatStyle.MEDIUM)
    .format(time.atZone(ZoneId.systemDefault()))
