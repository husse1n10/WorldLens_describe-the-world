import 'package:flutter/material.dart';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'app.dart';
import 'store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  LicenseRegistry.addLicense(() async* {
    yield LicenseEntryWithLineBreaks(['Atkinson Hyperlegible Next'], await rootBundle.loadString('assets/fonts/atkinson-license.txt'));
  });
  final store = AppStore();
  await store.load();
  runApp(WorldApp(store: store));
}
