package syscode.platform
{
   import flash.display.MovieClip;
   import flash.events.Event;
   import flash.net.SharedObject;
   import flash.text.TextField;
   import flash.text.TextFieldType;

   /**
    * Browser stand-in for the AIR Android platform class. The game modules call
    * these through syscode.Platform when Config.android is set; billing, ads and
    * Facebook are not available on the web, persistence uses SharedObject.
    */
   public class Android extends MovieClip
   {
      public function Android()
      {
         super();
         trace("Dobyvatel Revival web platform layer");
      }
      public function CheckBillingSupport(key:String):void {}
      public function QueryBillingItems(eldorado:Boolean, callback:Function):void { if(callback != null) callback(null); }
      public function MakePlayPurchase(id:String, payload:String, callback:Function):void { if(callback != null) callback(null); }
      public function QueryPlayInventory(callback:Function):void { if(callback != null) callback(null); }
      public function ConsumeInventoryItem(id:String):void {}
      public function CheckPurchasedItem(id:String):Boolean { return false; }
      public function manualFinishTransaction(id:String):void {}
      public function CheckAdMobSupport(publisher:String, unit:String):Boolean { return false; }
      public function LoadInterstitial(callback:Function, preload:Boolean):Boolean { if(callback != null) callback(false); return false; }
      public function ShowInterstitial(callback:Function, id:String=""):void { if(callback != null) callback(); }
      public function OnExitApplication(event:Event):void {}
      public function FacebookLogin(appId:String, callback:Function):void { if(callback != null) callback(null); }
      public function FacebookLogout(appUrl:String, callback:Function):void { if(callback != null) callback(null); }
      public function FacebookInvite(a:String, b:String, c:String, callback:Function):void { if(callback != null) callback(null); }

      public function LoadPersistentData(key:String):Object
      {
         try { return SharedObject.getLocal("dobyvatel_revival", "/").data[key]; }
         catch(error:Error) {}
         return null;
      }

      public function SavePersistentData(key:String, value:Object):Boolean
      {
         try
         {
            var storage:SharedObject = SharedObject.getLocal("dobyvatel_revival", "/");
            if(value == null) delete storage.data[key];
            else storage.data[key] = value;
            storage.flush();
            return true;
         }
         catch(error:Error) {}
         return false;
      }

      /** Only used for right-to-left languages; a plain input field is enough here. */
      public function CreateStageText(stageRef:*, x:*, y:*, width:*, height:*, multiline:Boolean):Object
      {
         var tf:TextField = new TextField();
         tf.type = TextFieldType.INPUT;
         tf.multiline = multiline;
         tf.x = x; tf.y = y; tf.width = width; tf.height = height;
         if(stageRef) stageRef.addChild(tf);
         return tf;
      }
   }
}
