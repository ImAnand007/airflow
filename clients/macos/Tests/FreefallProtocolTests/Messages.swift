import FreefallProtocol
import Foundation
import Testing

@Test func keySetAndModelsListRideTheWire() throws {
    let key = try encode(ClientMessage.keySet(KeySet(vendor: "openai", value: "sk-test")))
    let keyFields = try #require(JSONSerialization.jsonObject(with: key) as? [String: Any])
    #expect(keyFields["type"] as? String == "key_set")
    #expect(keyFields["vendor"] as? String == "openai")
    #expect(keyFields["value"] as? String == "sk-test")
    #expect(try ClientMessage.decode(line: key) == .keySet(KeySet(vendor: "openai", value: "sk-test")))

    let list = try encode(ClientMessage.modelsList(ModelsList(vendor: "local")))
    let listFields = try #require(JSONSerialization.jsonObject(with: list) as? [String: Any])
    #expect(listFields["type"] as? String == "models_list")
    #expect(listFields["vendor"] as? String == "local")
    #expect(try ClientMessage.decode(line: list) == .modelsList(ModelsList(vendor: "local")))
}

@Test func modelsRecordCarriesTheVendorAndItsIds() throws {
    let line = #"{"v":1,"type":"models","vendor":"gemini","ids":["gemini-3.1-flash-lite","gemini-3.5-flash"]}"#
    let event = try #require(try CoreMessage.decode(line: Data(line.utf8)))

    #expect(event == .models(Models(vendor: "gemini", ids: ["gemini-3.1-flash-lite", "gemini-3.5-flash"])))
    #expect(try JSONSerialization.jsonObject(with: encode(event)) as? NSDictionary
        == JSONSerialization.jsonObject(with: Data(line.utf8)) as? NSDictionary)
}

@Test func accountsReadTheVendorListWhenPresentAndDefaultToEmpty() throws {
    let without = try JSONDecoder().decode(Accounts.self, from: Data(
        #"{"claude":false,"chatgpt":false,"key":true}"#.utf8))
    #expect(without.vendors.isEmpty)

    let line = #"{"claude":false,"chatgpt":false,"key":true,"vendors":[{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":true},{"name":"ollama","key_env":null,"local":true,"usable":true}]}"#
    let accounts = try JSONDecoder().decode(Accounts.self, from: Data(line.utf8))

    #expect(accounts.vendors.map(\.name) == ["openai", "ollama"])
    #expect(accounts.vendors[0].keyEnv == "OPENAI_API_KEY")
    #expect(accounts.vendors[0].local == false && accounts.vendors[0].usable)
    #expect(accounts.vendors[1].keyEnv == nil && accounts.vendors[1].local)
}

@Test func accountsKeepTheirShapeForAnOlderCore() throws {
    let legacy = try JSONDecoder().decode(Accounts.self, from: Data(
        #"{"claude":false,"chatgpt":false,"key":true}"#.utf8))
    let encoded = try JSONEncoder().encode(legacy)
    let fields = try #require(JSONSerialization.jsonObject(with: encoded) as? [String: Any])

    #expect(fields["vendors"] == nil)
}
