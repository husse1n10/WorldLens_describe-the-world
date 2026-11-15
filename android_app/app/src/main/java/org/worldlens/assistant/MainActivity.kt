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
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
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
            var azurePermission by remember { mutableStateOf(false) }
            var adminPermission by remember { mutableStateOf(false) }
            val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
                if (allowed) model.startCamera(azurePermission, adminPermission) else model.cameraPermissionDenied()
            }
            val mic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
                if (allowed) model.startRecording() else model.microphonePermissionDenied()
            }
            val scheme = if (isSystemInDarkTheme()) darkColorScheme(primary = Color(0xFF82D6C8))
                else lightColorScheme(primary = Color(0xFF00685D))
            MaterialTheme(colorScheme = scheme) {
                AssistantScreen(
                    model,
                    requestCamera = { allowAzure, allowAdmin ->
                        azurePermission = allowAzure
                        adminPermission = allowAdmin
                        if (hasPermission(Manifest.permission.CAMERA)) model.startCamera(allowAzure, allowAdmin)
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
private fun AssistantScreen(model: AssistantModel, requestCamera: (Boolean, Boolean) -> Unit, requestMic: () -> Unit) {
    var consentDialog by remember { mutableStateOf(false) }
    var azureConsent by remember { mutableStateOf(false) }
    var adminConsent by remember { mutableStateOf(false) }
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
                    Row(
                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(
                            value = model.useAccount,
                            enabled = !model.working,
                            role = Role.Checkbox,
                            onValueChange = { model.useAccount = it },
                        ),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Checkbox(checked = model.useAccount, onCheckedChange = null)
                        Text("Use a WorldLens account")
                    }
                    if (model.useAccount) {
                        OutlinedTextField(
                            value = model.username,
                            onValueChange = { model.username = it },
                            modifier = Modifier.fillMaxWidth(),
                            label = { Text("Username") },
                            singleLine = true,
                            enabled = !model.working,
                        )
                    }
                    OutlinedTextField(
                        value = if (model.useAccount) model.password else model.token,
                        onValueChange = { if (model.useAccount) model.password = it else model.token = it },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text(if (model.useAccount) "Password" else "App access token") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        enabled = !model.working,
                    )
                    Action(if (model.useAccount) "Sign in" else "Connect", model::connect, enabled = !model.working)
                } else {
                    Heading("Camera")
                    Text(model.cameraState.label)
                    if (model.cameraState == CameraState.Live) {
                        model.cameraPreview?.let { CameraPreviewPanel(it) }
                    }
                    if (model.canStart) {
                        Action("Start with permission", {
                            azureConsent = false
                            adminConsent = false
                            consentDialog = true
                        })
                        if (!model.signedInWithAccount) {
                            TextButton(onClick = model::changeConnection) { Text("Change backend connection") }
                        }
                    }
                    if (model.signedInWithAccount) {
                        TextButton(onClick = model::signOut, enabled = !model.deleting) { Text("Sign out") }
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
                        Heading("Choose a task")
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            AssistantTask.entries.forEach { task ->
                                FilterChip(
                                    selected = model.task == task,
                                    onClick = { model.selectTask(task) },
                                    label = { Text(task.name) },
                                    modifier = Modifier.heightIn(min = 48.dp),
                                    enabled = !model.recording && !model.working && !model.deleting,
                                )
                            }
                        }
                        when (model.task) {
                            AssistantTask.Read -> {
                                Heading("Read visible text")
                                Text("Aim at a sign or label and hold the phone steady. Read uses a fresh camera snapshot.")
                                if (model.cameraState == CameraState.Off) Text("Recall is available for earlier frames.")
                                Action("Read sign", { model.readSign() }, enabled = model.canRead)
                                if (model.azureReadAllowed) {
                                    Action("Read with Azure", { model.readSign(useAzure = true) }, enabled = model.canRead)
                                }
                            }
                            AssistantTask.Find -> FindControls(model, requestMic, capabilities)
                            AssistantTask.Recall -> {
                                Heading("Recall an earlier view")
                                Text("Ask about something from the last five minutes, such as the sign you just passed.")
                                if (capabilities.voiceInput) {
                                    if (model.recording) Action("Stop recording and ask", model::finishRecording)
                                    else Action("Record recall question", requestMic, enabled = model.canRecord)
                                }
                                OutlinedTextField(
                                    value = model.question,
                                    onValueChange = { model.question = it.take(1000) },
                                    modifier = Modifier.fillMaxWidth(),
                                    label = { Text("Your question") },
                                    placeholder = { Text("What did the earlier sign say?") },
                                    minLines = 2,
                                    enabled = model.canAsk,
                                )
                                Action("Ask about earlier frames", { model.askQuestion() }, model.canAsk && model.question.isNotBlank())
                            }
                        }
                        model.answer?.let { reply ->
                            Heading("Answer")
                            if (reply.readProvider == "azure") Text("Read with Azure")
                            if (reply.readProvider == "local_fallback") Text("Read on laptop · Azure was unavailable or unsure")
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
                    if (model.signedInWithAccount) {
                        Row(
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(
                                value = adminConsent,
                                role = Role.Checkbox,
                                onValueChange = { adminConsent = it },
                            ),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Checkbox(checked = adminConsent, onCheckedChange = null)
                            Text("Everyone agrees that WorldLens administrators may view this session’s protected video and memory.")
                        }
                    }
                    if (capabilities.azureConsentVersion != null) {
                        Row(
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(
                                value = azureConsent,
                                role = Role.Checkbox,
                                onValueChange = { azureConsent = it },
                            ),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Checkbox(checked = azureConsent, onCheckedChange = null)
                            Text("Allow Azure reading for this session")
                        }
                        Text("Read with Azure sends one face-covered snapshot to Microsoft. " +
                            "Azure may keep the image and result for up to 24 hours.")
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    consentDialog = false
                    requestCamera(azureConsent, adminConsent)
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
private fun FindControls(model: AssistantModel, requestMic: () -> Unit, capabilities: Capabilities) {
    var picking by remember { mutableStateOf(false) }
    Heading("Find a common object")
    Text("Choose an object and hold the phone steady while WorldLens checks its position in the camera view.")
    if (!capabilities.objectsReady) Text("Find needs the object detection model to be available on the laptop.")
    Box(Modifier.fillMaxWidth()) {
        OutlinedButton(
            onClick = { picking = true },
            enabled = !model.working && !model.recording && !model.deleting,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
        ) { Text("Object · ${model.findTarget.label(model.language)}") }
        DropdownMenu(expanded = picking, onDismissRequest = { picking = false }) {
            FindTarget.entries.forEach { target ->
                DropdownMenuItem(
                    text = { Text(target.label(model.language)) },
                    onClick = {
                        picking = false
                        model.selectFindTarget(target)
                    },
                )
            }
        }
    }
    Action("Find ${model.findTarget.label(model.language)}", model::findObject, enabled = model.canFind)
    if (capabilities.voiceInput) {
        if (model.recording) Action("Stop recording and find", model::finishRecording)
        else Action("Say the object name", requestMic, enabled = model.canRecord)
    }
    model.findReply?.let { reply ->
        Heading("Find result")
        Text(reply.text, style = MaterialTheme.typography.bodyLarge)
        reply.capturedAt?.let { Text("Camera frame at ${displayTime(it)}") }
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
