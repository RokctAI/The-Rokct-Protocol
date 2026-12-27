// Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published
// by the Free Software Foundation, version 3.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program. If not, see <https://www.gnu.org/licenses/>.

// Opens the app with its made-up data (TOUR_MODE) and walks its first screens:
// the steps of the app's guided tour, which already know how to sign in. After
// each step it looks at the page. apps.py puts this file into the composed app
// in place of APP_PACKAGE; open_app.py reads what it says from the phone's log.
//
// It never calls tester.pump: the app draws its own frames, and a pump can
// wait for ever on a slow phone (see the guided tour's runner).
//
// After the steps come the app's own checks, if it has any: phone.dart.

import 'dart:async';

import 'package:auto_route/auto_route.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

import 'package:APP_PACKAGE/main.dart' as app;

import 'phone.dart';
import 'phone_checks.g.dart';
import 'tour_steps.g.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized().framePolicy =
      LiveTestWidgetsFlutterBindingFramePolicy.fullyLive;
  testWidgets('the app opens', _walk, timeout: const Timeout(Duration(minutes: 30)));
}

Future<void> _walk(WidgetTester tester) async {
  final bool again = await Phone.prop('debug.apptest.again') == '1';
  await _say('START', 'app');
  try {
    await tourSetup().timeout(const Duration(minutes: 2));
  } catch (e) {
    await _say('BAD', 'start', 'the setup before it failed (${e.runtimeType})');
  }
  app.main();
  // The opening picture, the words of the language and the look whether
  // somebody is signed in come first. Words on a page end the wait.
  if (!await _until(() => _path(tester) != '/' && _look(tester).words > 0, 90)) {
    await _say('BAD', 'first-page', 'it never got past its opening picture');
  }
  await _wait(4000);
  await _judge(tester, 'first-page');
  int pages = 1;
  for (final TourStep step in again ? const <TourStep>[] : tourSteps.take(tourSteps.indexWhere((TourStep s) => s.key == 'demo_sign_in') + 2)) {
    try {
      await step.action(tester, AutoRouter.of(tester.element(find.byType(Navigator).first)))
          .timeout(const Duration(seconds: 90));
    } catch (e) {
      await _say('BAD', step.key, 'the step does not work (${e.runtimeType})');
    }
    await _wait(step.settleMs);
    // The page people land on after signing in counts too, tour picture or not.
    if (step.screenshot || step.key == 'demo_sign_in') {
      await _judge(tester, step.key);
      pages++;
    } else {
      await _say('STEP', step.key);
    }
  }
  final bool voice = await Phone.prop('debug.apptest.voice') == '1', ears = await Phone.prop('debug.apptest.ears') == '1';
  for (final MapEntry<String, PhoneCheck> check in phoneChecks.entries) {
    final Phone phone = Phone(check.key, again: again, voice: voice, ears: ears);
    await _say('STEP', check.key);
    try {
      await check.value(tester, phone).timeout(const Duration(minutes: 4));
    } catch (e) {
      await phone.wrong('the check does not work (${e.runtimeType})');
    }
  }
  await _say('DONE', '$pages');
  if (again) await _widgets();
  // The last picture may still have to be taken. open_app.py doesn't wait for this.
  await _wait(20000);
}

/// Says what is wrong with the page, then holds it still for the picture.
/// Asks the phone to put the app's home screen widgets on it, as a button in
/// the app would. open_app.py names them one by one, presses Add and looks.
Future<void> _widgets() async {
  String last = '';
  final DateTime end = DateTime.now().add(const Duration(minutes: 5));
  while (DateTime.now().isBefore(end)) {
    final String name = await Phone.prop('debug.apptest.widget');
    if (name == 'none') return;
    if (!name.contains('.')) last = ''; // it may be asked for once more
    if (name.contains('.') && name != last) {
      last = name;
      try {
        await const MethodChannel('home_widget')
            .invokeMethod<void>('requestPinWidget', <String, String>{'qualifiedAndroidName': name});
        await _say('WIDGET', name, 'asked');
      } catch (_) {
        await _say('WIDGET', name, 'no');
      }
    }
    await _wait(1000);
  }
}

Future<void> _judge(WidgetTester tester, String key) async {
  // A page may still be loading: it gets a while longer before it counts.
  await _until(() => _look(tester).problem == null, 20);
  final _Page page = _look(tester);
  if (page.problem != null) await _say('BAD', key, page.problem!);
  // base_sdk opens this page when the app has no page of its own to open.
  if ((key == 'first-page' || key == 'demo_sign_in') && _path(tester) == '/no-connection') {
    await _say('BAD', key, 'it opens on "No internet connection", not on a page of its own');
  }
  if (key == 'demo_sign_in' && !await _until(() => _path(tester) != '/login', 20)) {
    await _say('BAD', key, 'signing in leads nowhere, it stays on the sign-in page');
  }
  await _say('PAGE', key, '${page.words} words');
  await _wait(2500);
}

/// Where the app is now. '/' is base_sdk's opening picture. Throws while there is no page at all.
String _path(WidgetTester tester) => AutoRouter.of(tester.element(find.byType(Navigator).first)).root.currentPath;

class _Page {
  const _Page(this.words, this.problem);
  final int words;
  final String? problem;
}

/// What a person can read on the page now.
_Page _look(WidgetTester tester) {
  final Size size = tester.view.physicalSize / tester.view.devicePixelRatio;
  final Rect screen = Offset.zero & size;
  int words = 0;
  for (final Element e in find.byType(RichText).evaluate()) {
    final RenderObject? box = e.renderObject;
    if (box is! RenderBox || !box.attached || !box.hasSize || box.size.isEmpty) continue;
    // Icons are letters of a private kind, so they don't count as words.
    final String text = (e.widget as RichText).text.toPlainText().replaceAll(RegExp(r'[\s\uE000-\uF8FF\uFFFC]'), '');
    if (text.isNotEmpty && screen.overlaps(box.localToGlobal(Offset.zero) & box.size)) words++;
  }
  final int broken = find.byType(ErrorWidget).evaluate().length;
  return _Page(
      words,
      broken > 0
          ? 'a part of the page broke ($broken)'
          : words == 0
              ? 'nothing to read on it'
              : null);
}

Future<bool> _until(bool Function() ready, int seconds) => Phone.until(ready, seconds);

Future<void> _wait(int ms) => Phone.wait(ms);

Future<void> _say(String kind, String key, [String rest = '']) => Phone.say(kind, key, rest);
