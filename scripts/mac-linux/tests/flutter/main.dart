import 'package:flutter/widgets.dart';
void main()=>runApp(const Probe());
class Probe extends StatefulWidget {
  const Probe({super.key});
  State<Probe> createState()=>_Probe();
}
class _Probe extends State<Probe>{
  bool tapped=false;
  Widget build(BuildContext context)=>GestureDetector(onTap:()=>setState(()=>tapped=!tapped),child:Column(children:[Expanded(child:ColoredBox(color:tapped?const Color(0xff00cc55):const Color(0xffff3311),child:const SizedBox.expand())),const Expanded(child:ColoredBox(color:Color(0xff1144ff),child:Center(child:Text("主页 Flutter 123",textDirection:TextDirection.ltr,style:TextStyle(color:Color(0xffffffff),fontSize:32)))))]));
}
