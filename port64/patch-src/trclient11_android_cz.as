package
{
   import flash.display.Sprite;
   import flash.events.Event;
   import flash.events.IOErrorEvent;
   import flash.events.MouseEvent;
   import flash.filesystem.File;
   import flash.filesystem.FileMode;
   import flash.filesystem.FileStream;
   import flash.net.SharedObject;
   import flash.net.URLLoader;
   import flash.net.URLRequest;
   import flash.text.TextField;
   import flash.text.TextFieldType;
   import flash.text.TextFormat;
   import syscode.platform.Android;
   
   [SWF(width="800", height="480", backgroundColor="#ffffff", frameRate="60")]
   [SWF(frameRate="60",backgroundColor="#161522",width="800",height="480")]
   public class trclient11_android_cz extends Android
   {
      
      private var panel:Sprite;
      
      private var addressInput:TextField;
      
      private var statusText:TextField;
      
      private var configLoader:URLLoader;
      
      private var selectedAddress:String;
      
      private var busy:Boolean = false;
      
      public function trclient11_android_cz()
      {
         super();
         if(stage)
         {
            showSelector();
         }
         else
         {
            addEventListener(Event.ADDED_TO_STAGE,onAdded);
         }
      }
      
      private function onAdded(e:Event) : void
      {
         removeEventListener(Event.ADDED_TO_STAGE,onAdded);
         showSelector();
      }
      
      private function makeText(value:String, y:Number, size:int) : TextField
      {
         var t:TextField = new TextField();
         t.defaultTextFormat = new TextFormat("_sans",size,16777215,true);
         t.width = 720;
         t.height = 52;
         t.x = 40;
         t.y = y;
         t.selectable = false;
         t.text = value;
         panel.addChild(t);
         return t;
      }
      
      private function makeButton(label:String, y:Number, handler:Function) : void
      {
         var button:Sprite = new Sprite();
         button.graphics.beginFill(11963353);
         button.graphics.drawRoundRect(0,0,460,58,14,14);
         button.graphics.endFill();
         button.x = 170;
         button.y = y;
         button.buttonMode = true;
         button.mouseChildren = false;
         var t:TextField = new TextField();
         t.defaultTextFormat = new TextFormat("_sans",22,1447202,true);
         t.width = 460;
         t.height = 43;
         t.y = 12;
         t.selectable = false;
         t.text = label;
         button.addChild(t);
         button.addEventListener(MouseEvent.CLICK,handler);
         panel.addChild(button);
      }
      
      private function loadSavedAddress() : String
      {
         var so:SharedObject;
         try
         {
            so = SharedObject.getLocal("dobyvatel_rev_server");
            if(so.data.address is String)
            {
               return String(so.data.address);
            }
         }
         catch(e:Error)
         {
            trace("Saved address unavailable: " + e.message);
         }
         return "127.0.0.1:18080";
      }
      
      private function saveAddress(value:String) : void
      {
         var so:SharedObject;
         try
         {
            so = SharedObject.getLocal("dobyvatel_rev_server");
            so.data.address = value;
            so.flush();
         }
         catch(e:Error)
         {
            trace("Could not save address: " + e.message);
         }
      }
      
      private function showSelector() : void
      {
         panel = new Sprite();
         panel.graphics.beginFill(1447202);
         panel.graphics.drawRect(0,0,800,480);
         panel.graphics.endFill();
         addChild(panel);
         makeText("DOBYVATEL REVIVAL",35,34);
         makeText("Vyber server",88,24);
         makeText("Adresa vlastniho serveru (IP:port)",138,18);
         addressInput = new TextField();
         addressInput.type = TextFieldType.INPUT;
         addressInput.defaultTextFormat = new TextFormat("_sans",22,16777215);
         addressInput.background = true;
         addressInput.backgroundColor = 3156547;
         addressInput.border = true;
         addressInput.borderColor = 11963353;
         addressInput.width = 540;
         addressInput.height = 46;
         addressInput.x = 130;
         addressInput.y = 180;
         addressInput.text = loadSavedAddress();
         panel.addChild(addressInput);
         makeButton("Vlastni server - Pripojit",245,connectCustom);
         makeButton("Vychozi server",325,connectDefault);
         statusText = makeText("",405,17);
      }
      
      private function startGame(configPath:String) : void
      {
         if(panel != null && contains(panel))
         {
            removeChild(panel);
            panel = null;
         }
         BootLoader.StartBoot(this,{
            "mobile":true,
            "ios":false,
            "siteid":"cz",
            "clientparams":configPath,
            "appbaseurl":"app:/client/"
         });
      }
      
      private function connectDefault(e:MouseEvent) : void
      {
         if(busy)
         {
            return;
         }
         busy = true;
         startGame("app:/client/clientparams_cz.xml");
      }
      
      private function connectCustom(e:MouseEvent) : void
      {
         var address:String;
         var match:Array;
         var port:int;
         if(busy)
         {
            return;
         }
         address = addressInput.text.replace(/^\s+|\s+$/g,"");
         match = /^([A-Za-z0-9.-]+):([0-9]{1,5})$/.exec(address);
         if(match == null)
         {
            statusText.text = "Pouzij format IP:port (napr. 192.168.1.50:18080)";
            return;
         }
         port = int(match[2]);
         if(port < 1 || port > 65535)
         {
            statusText.text = "Neplatny port (1-65535).";
            return;
         }
         busy = true;
         selectedAddress = address;
         statusText.text = "Nacitam konfiguraci...";
         configLoader = new URLLoader();
         configLoader.addEventListener(Event.COMPLETE,onConfigLoaded);
         configLoader.addEventListener(IOErrorEvent.IO_ERROR,onConfigError);
         try
         {
            configLoader.load(new URLRequest("app:/client/clientparams_cz.xml"));
         }
         catch(err:Error)
         {
            busy = false;
            statusText.text = "Chyba nacitani: " + err.message;
         }
      }
      
      private function onConfigLoaded(e:Event) : void
      {
         var xml:XML;
         var parts:Array;
         var host:String;
         var port:String;
         var server:XML;
         var extdata:XML;
         var customFile:File;
         var stream:FileStream;
         try
         {
            xml = new XML(configLoader.data);
            parts = selectedAddress.split(":");
            host = String(parts[0]);
            port = String(parts[1]);
            server = xml.SERVER[0];
            extdata = xml.EXTDATA[0];
            if(server == null || extdata == null)
            {
               throw new Error("SERVER nebo EXTDATA chybi v XML");
            }
            server.@SERVERADDRESS = host;
            server.@HTTPPORT = port;
            extdata.@URIBASE = "http://" + selectedAddress + "/";
            customFile = File.applicationStorageDirectory.resolvePath("custom-clientparams.xml");
            stream = new FileStream();
            stream.open(customFile,FileMode.WRITE);
            stream.writeUTFBytes(xml.toXMLString());
            stream.close();
            saveAddress(selectedAddress);
            trace("Custom server: " + selectedAddress);
            trace("Custom configuration: " + customFile.url);
            statusText.text = "Pripojuji k " + selectedAddress;
            startGame(customFile.url);
         }
         catch(err:Error)
         {
            busy = false;
            statusText.text = "Chyba konfigurace: " + err.message;
            trace("Custom configuration error: " + err);
         }
      }
      
      private function onConfigError(e:IOErrorEvent) : void
      {
         busy = false;
         statusText.text = "Nelze nacist vychozi konfiguraci.";
         trace("Config loading failed: " + e.text);
      }
   }
}

