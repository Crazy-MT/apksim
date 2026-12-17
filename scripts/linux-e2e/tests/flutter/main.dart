import 'package:flutter/material.dart';

void main() => runApp(const MaterialApp(home: Probe()));

class Probe extends StatefulWidget {
  const Probe({super.key});

  @override
  State<Probe> createState() => _ProbeState();
}

class _ProbeState extends State<Probe> {
  String name = '';
  String status = '等待提交';

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Flutter 控件测试')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      Text(status),
      TextField(
        decoration: const InputDecoration(hintText: '输入昵称'),
        onChanged: (value) => name = value,
      ),
      Semantics(
        identifier: 'save',
        child: ElevatedButton(
          onPressed: () => setState(() => status = '已提交 $name'),
          child: const Text('提交'),
        ),
      ),
      const ElevatedButton(onPressed: null, child: Text('不可用')),
      for (var i = 0; i < 18; i++) ListTile(title: Text('条目 $i')),
      ElevatedButton(
        onPressed: () => setState(() => status = '已完成'),
        child: Text(status == '已完成' ? status : '完成'),
      ),
    ]),
  );
}
